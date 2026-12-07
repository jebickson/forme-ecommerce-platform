import requests
import getpass

api_key = getpass.getpass("Enter Brevo API key: ")
recipient = input("Enter recipient email: ")

response = requests.post(
    "https://api.brevo.com/v3/smtp/email",
    headers={
        "api-key": api_key,
        "Content-Type": "application/json"
    },
    json={
        "sender": {
            "name": "Forme",
            "email": "jebisam12@gmail.com"
        },
        "to": [{"email": recipient}],
        "subject": "Forme - Brevo Email Test",
        "htmlContent": """
            <h1>Welcome to Forme!</h1>
            <p>Brevo email service is working.</p>
        """
    },
    timeout=30
)

print(response.status_code)
print(response.text)