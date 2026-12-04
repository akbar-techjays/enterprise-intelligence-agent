# hr-portal

HR Platform (Project C) — Northwind Labs (fictional). Synthetic demo repository.

Internal portal for employee onboarding and approval workflows.

## Features
- Employee onboarding workflow
- **Reliable email delivery** to new hires and managers
- Manager → HR approval workflow

## Run
```bash
pip install -r requirements-dev.txt
python -m aiosmtpd -n -l 127.0.0.1:1025          # local mail catcher (prints emails)
SMTP_HOST=127.0.0.1 SMTP_PORT=1025 flask --app src.app run --port 5100
```
Open http://127.0.0.1:5100. Data is in memory and resets on restart.
