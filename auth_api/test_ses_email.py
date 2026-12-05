from getpass import getpass
from email_service import send_otp_email

recipient = input("Enter verified SES recipient email: ").strip()

try:
    send_otp_email(recipient, "482916", "registration")
    print("SUCCESS: Test email sent through Amazon SES.")
except Exception as exc:
    print("EMAIL TEST FAILED")
    print("Error type:", type(exc).__name__)
    print("Error:", str(exc))
