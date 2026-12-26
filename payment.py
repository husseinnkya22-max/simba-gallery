
# payments.py

import os
import uuid
import requests

from decimal import Decimal
from dotenv import load_dotenv

load_dotenv()

SECRET_KEY = os.environ["FLUTTERWAVE_KEY"]
BASE_URL = "https://api.flutterwave.com/v3"

HEADERS = {
    "Authorization": f"Bearer {SECRET_KEY}",
    "Content-Type": "application/json"
}

# Generate a unique transaction reference
def generate_tx_ref():
    return "order-" + uuid.uuid4().hex

# Create a bank card payment
def create_payment(tx_ref, amount, currency,
                   email, name, redirect_url):

    payload = {
        "tx_ref": tx_ref,
        "amount": str(amount),
        "currency": currency,
        "redirect_url": redirect_url,

        "payment_options": "card",

        "customer": {
            "email": email,
            "name": name
        },

        "customizations": {
            "title": "My Store",
            "description": "Bank card payment"
        }
    }

    response = requests.post(
        f"{BASE_URL}/payments",
        json=payload,
        headers=HEADERS,
        timeout=30
    )

    response.raise_for_status()

    result = response.json()

    if result.get("status") != "success":
        raise ValueError("Payment creation failed")

    return result["data"]["link"]

# Verify a completed payment
def verify_payment(transaction_id, tx_ref,
                   expected_amount, expected_currency):

    transaction_id = int(transaction_id)

    response = requests.get(
        f"{BASE_URL}/transactions/{transaction_id}/verify",
        headers=HEADERS,
        timeout=30
    )

    response.raise_for_status()

    result = response.json()

    if result.get("status") != "success":
        return None

    data = result["data"]

    if (
        data["status"] == "successful"
        and data["tx_ref"] == tx_ref
        and str(data["id"]) == str(transaction_id)
        and Decimal(str(data["amount"])) ==
            Decimal(str(expected_amount))
        and data["currency"] == expected_currency
        and data["payment_type"] == "card"
    ):

        return {
            "transaction_id": data["id"],
            "tx_ref": data["tx_ref"],
            "flw_ref": data.get("flw_ref"),
            "amount": data["amount"],
            "currency": data["currency"],
            "status": data["status"],
            "payment_type": data["payment_type"],
            "charged_amount": data.get("charged_amount")
        }

    return None