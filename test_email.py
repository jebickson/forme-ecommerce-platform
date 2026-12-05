import resend
import getpass

resend.api_key = getpass.getpass("Enter Resend API key: ")

response = resend.Emails.send({
    "from": "Forme <onboarding@resend.dev>",
    "to": ["jebisam12@gmail.com"],
    "subject": "Forme - Email Test",
    "html": "<h1>Welcome to Forme!</h1><p>Email service is working.</p>"
})

print(response)