# Botão de Pânico via Telegram

Projeto de botão de pânico que envia um alerta e compartilha a localização em tempo real com contatos ou grupos do Telegram.

## Como funciona

1. O usuário aciona **🚨 PÂNICO**.
2. O sistema envia uma mensagem de alerta e a primeira localização aos destinos configurados.
3. As atualizações da localização são encaminhadas enquanto o alerta estiver ativo.
4. O usuário aciona **🛑 PARAR** para encerrar o alerta e o compartilhamento.


## Implementações

### `bot.py` — bot conversacional

Executa como um bot do Telegram. O usuário usa `/start` para exibir os botões e pode compartilhar a localização em tempo real diretamente com o bot.

Dependências:

```bash
pip install python-telegram-bot
```

Configure as variáveis de ambiente:

```bash
export BOT_TOKEN="token fornecido pelo BotFather"
export CONTATOS="-1001234567890,123456789"
export NOME="Nome da pessoa"
# Opcional: restringe o uso aos IDs informados
export AUTORIZADOS="123456789"
```

Descubra o ID de um chat enviando `/meuid` ao bot. Depois, execute:

```bash
python bot.py
```

### `panico.py` — Android com Termux

Executa o acionamento localmente e obtém a posição pelo GPS ou pela rede usando o Termux:API. Instale os requisitos:

```bash
pkg install python termux-api
pip install requests
```

Crie `config.env` na mesma pasta:

```env
BOT_TOKEN=token fornecido pelo BotFather
CHAT_IDS=-1001234567890,123456789
NOME=Nome da pessoa
```

Execute o script no Termux:

```bash
python panico.py
```

O primeiro acionamento inicia o alerta; executar novamente encerra o alerta ativo. O Termux precisa ter permissão para localização e acesso à internet.

## Observações importantes

- O bot deve estar adicionado aos grupos ou chats configurados e ter permissão para enviar mensagens.
- Tokens do Telegram e arquivos de configuração não devem ser publicados no repositório.
- As sessões do `bot.py` ficam apenas em memória; se o processo reiniciar, o alerta ativo não será recuperado.
- A precisão e a disponibilidade da localização dependem do GPS, da rede e das permissões do dispositivo.
- Teste o fluxo com antecedência e confirme se todos os contatos recebem alertas e atualizações.
