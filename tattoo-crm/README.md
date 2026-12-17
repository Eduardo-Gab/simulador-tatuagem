# TattooCRM (MVP)

Simulador de tattoo no braço + pedidos de orçamento + CRM e estoque para tatuadores.

## Rodar no Windows (PowerShell)
    cd C:\projetos\tattoo-crm
    python -m venv venv
    venv\Scripts\activate
    pip install -r requirements.txt
    python app.py
Abra http://127.0.0.1:5000/cadastro, crie a conta e acesse o link do simulador mostrado no painel.

## Antes de colocar online
- Defina a variável SECRET_KEY (valor longo e aleatório) e rode com gunicorn/waitress, sem debug.
- Use HTTPS e, no mínimo, limite de requisições no endpoint /t/<slug>/enviar (ex.: Flask-Limiter).
- Fotos de clientes são dados pessoais (LGPD): informe isso no formulário e tenha como apagar.

## Avisos automáticos (e-mail e WhatsApp)
Os alertas aparecem sempre no painel, e há botões "Lembrar cliente" (abre o WhatsApp com a mensagem pronta).
Para o envio automático, defina variáveis de ambiente (no PythonAnywhere, no arquivo WSGI, com os.environ[...]):
- E-mail: SMTP_HOST, SMTP_PORT (587), SMTP_USER, SMTP_PASS, SMTP_FROM
- WhatsApp: WHATSAPP_WEBHOOK_URL (serviço de envio; ajuste send_whatsapp em extras.py ao formato dele)
- Lembretes de sessão e contas: CRON_TOKEN (texto aleatório) e um agendador que abra https://SEUSITE/cron/SEU_TOKEN a cada ~10 min
