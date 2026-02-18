# config.py
# ------------------------------------
# This file holds all configurations
# like Secret Key, Database connection
# details, Email settings, Razorpay keys etc.
# ------------------------------------

SECRET_KEY = "abc123"   # used for sessions

RAZORPAY_KEY_ID = "rzp_test_SFyPCTlfnOolvA"
RAZORPAY_KEY_SECRET = "zYPXpkOx8drHMFMpc5UYsD1P"


# MySQL Database Configuration
DB_HOST = "localhost"
DB_USER = "root"
DB_PASSWORD = "Soma@2003"  # keep empty if no password
DB_NAME = "smartcart_db"


# Email SMTP Settings
MAIL_SERVER = 'smtp.gmail.com'
MAIL_PORT = 587
MAIL_USE_TLS = True
MAIL_USERNAME = 'somavarshith302@gmail.com'
MAIL_PASSWORD = 'jwxg kcnl vryc xwjw'   # Gmail App Password
