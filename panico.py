#!/usr/bin/env python3
"""
Botão de pânico via Telegram.

Funcionamento:
  1º acionamento -> envia alerta de texto + localização ao vivo (atualizada
                    a cada INTERVALO segundos) para todos os CHAT_IDS.
  2º acionamento -> encerra a localização ao vivo e avisa que acabou.

Requisitos (Termux): pkg install python termux-api ; pip install requests
"""

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import requests

# ----------------------------------------------------------------------
# CONFIGURAÇÕES AJUSTÁVEIS
# ----------------------------------------------------------------------
DURACAO = 86400    # tempo máximo de compartilhamento, em segundos (60 a 86400)
INTERVALO = 10     # segundos entre cada atualização da posição
TENTATIVAS = 3     # tentativas de envio caso a internet falhe

# Arquivos ficam na mesma pasta do script
BASE = Path(__file__).resolve().parent
CONFIG_FILE = BASE / "config.env"   # token, ids e nome
PID_FILE = BASE / "panico.pid"      # indica que um alerta está ativo


class Parar(Exception):
    """Lançada quando o botão é acionado de novo (pedido para encerrar)."""


# ----------------------------------------------------------------------
# LEITURA DA CONFIGURAÇÃO
# ----------------------------------------------------------------------
def carregar_config():
    """Lê o config.env no formato CHAVE=valor e devolve um dicionário."""
    if not CONFIG_FILE.exists():
        sys.exit(f"Arquivo de configuração não encontrado: {CONFIG_FILE}")
    cfg = {}
    for linha in CONFIG_FILE.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        cfg[chave.strip()] = valor.strip()
    for obrigatoria in ("BOT_TOKEN", "CHAT_IDS"):
        if not cfg.get(obrigatoria):
            sys.exit(f"Falta {obrigatoria} no config.env")
    return cfg


CFG = carregar_config()
API = f"https://api.telegram.org/bot{CFG['BOT_TOKEN']}"
CHAT_IDS = [c.strip() for c in CFG["CHAT_IDS"].split(",") if c.strip()]
NOME = CFG.get("NOME", "Alguém")


# ----------------------------------------------------------------------
# COMUNICAÇÃO COM O TELEGRAM
# ----------------------------------------------------------------------
def chamar(metodo, tentativas=1, **dados):
    """Chama um método da API do Telegram. Retorna o JSON ou None se falhar."""
    for i in range(tentativas):
        try:
            r = requests.post(f"{API}/{metodo}", data=dados, timeout=15)
            return r.json()
        except Exception as e:
            print(f"[{metodo}] falha (tentativa {i + 1}): {e}")
            time.sleep(2)
    return None


def enviar_texto(texto):
    """Envia uma mensagem de texto para todos os destinos."""
    for chat in CHAT_IDS:
        chamar("sendMessage", tentativas=TENTATIVAS, chat_id=chat, text=texto)


# ----------------------------------------------------------------------
# GPS (via Termux:API)
# ----------------------------------------------------------------------
_ultima_posicao = None  # guarda a última posição conhecida


def _ler_gps(provedor, limite):
    """Tenta ler a posição por um provedor ('gps' ou 'network')."""
    saida = subprocess.run(
        ["termux-location", "-p", provedor, "-r", "once"],
        capture_output=True, text=True, timeout=limite,
    )
    d = json.loads(saida.stdout)
    return float(d["latitude"]), float(d["longitude"])


def obter_localizacao():
    """
    Tenta GPS; se falhar, usa a localização por rede (mais rápida, menos
    precisa); se ambos falharem, reaproveita a última posição conhecida.
    """
    global _ultima_posicao
    for provedor, limite in (("gps", 20), ("network", 10)):
        try:
            _ultima_posicao = _ler_gps(provedor, limite)
            break
        except subprocess.TimeoutExpired:
            continue
        except Parar:
            raise
        except Exception:
            continue
    return _ultima_posicao


# ----------------------------------------------------------------------
# CONTROLE LIGA/DESLIGA (mesmo botão)
# ----------------------------------------------------------------------
def alerta_ativo():
    """Retorna o PID do alerta em andamento, ou None se não houver."""
    if not PID_FILE.exists():
        return None
    try:
        pid = int(PID_FILE.read_text().strip())
        os.kill(pid, 0)          # só verifica se o processo existe
        return pid
    except (ValueError, ProcessLookupError, PermissionError):
        PID_FILE.unlink(missing_ok=True)   # arquivo velho: limpa
        return None


def ao_receber_sinal(signum, frame):
    """Chamada quando chega o pedido de encerramento."""
    raise Parar()


# ----------------------------------------------------------------------
# ALERTA
# ----------------------------------------------------------------------
def executar_alerta():
    """Envia o alerta e mantém a localização ao vivo até ser parado."""
    mensagens = {}  # chat_id -> message_id da localização ao vivo

    try:
        # 1) Alerta de texto imediato (é ele que notifica o grupo).
        #    Sai antes do GPS, para não atrasar o aviso.
        enviar_texto(
            f"🚨 ALERTA DE PÂNICO 🚨\n{NOME} precisa de ajuda!\n"
            "A localização ao vivo será enviada logo abaixo 👇"
        )

        # 2) Espera a primeira posição (tenta até conseguir)
        pos = obter_localizacao()
        while pos is None:
            time.sleep(3)
            pos = obter_localizacao()
        lat, lon = pos

        # 3) Inicia a localização ao vivo em cada destino
        for chat in CHAT_IDS:
            r = chamar("sendLocation", tentativas=TENTATIVAS, chat_id=chat,
                       latitude=lat, longitude=lon, live_period=DURACAO)
            if r and r.get("ok"):
                mensagens[chat] = r["result"]["message_id"]
            else:
                print(f"Não foi possível iniciar localização em {chat}: {r}")

        # Link de mapa de apoio (abre em qualquer celular, mesmo sem Telegram)
        enviar_texto(f"📍 Última posição: https://www.google.com/maps?q={lat},{lon}")

        # 4) Loop de atualização
        fim = time.time() + DURACAO
        anterior = (lat, lon)
        while time.time() < fim:
            time.sleep(INTERVALO)
            pos = obter_localizacao()
            if pos is None or pos == anterior:
                continue    # sem posição nova: não precisa atualizar
            anterior = pos
            for chat, msg_id in mensagens.items():
                chamar("editMessageLiveLocation", chat_id=chat,
                       message_id=msg_id, latitude=pos[0], longitude=pos[1])

    except Parar:
        pass  # botão acionado de novo: segue para o encerramento

    finally:
        # Ignora novos sinais durante o encerramento, para terminar limpo
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        for chat, msg_id in mensagens.items():
            chamar("stopMessageLiveLocation", chat_id=chat, message_id=msg_id)
        enviar_texto(f"⏹️ {NOME} encerrou o compartilhamento de localização.")
        PID_FILE.unlink(missing_ok=True)


# ----------------------------------------------------------------------
# PRINCIPAL
# ----------------------------------------------------------------------
def main():
    # Se já existe um alerta rodando, este acionamento serve para PARAR.
    pid = alerta_ativo()
    if pid:
        os.kill(pid, signal.SIGTERM)
        print("Pedido de encerramento enviado.")
        return

    # Caso contrário, inicia um novo alerta.
    PID_FILE.write_text(str(os.getpid()))
    signal.signal(signal.SIGTERM, ao_receber_sinal)
    signal.signal(signal.SIGINT, ao_receber_sinal)

    # Impede o Android de suspender o processo (se o comando existir)
    try:
        subprocess.run(["termux-wake-lock"], timeout=5)
    except Exception:
        pass

    try:
        executar_alerta()
    finally:
        try:
            subprocess.run(["termux-wake-unlock"], timeout=5)
        except Exception:
            pass


if __name__ == "__main__":
    main()
