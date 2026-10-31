"""The common model every bank is mapped onto.

INFERRED from the concept lists in the three bank schema files' ground-truth blocks (no separate definition
was provided). Edge directions follow the ground truth wording: INITIATED is Account -> Transaction (the reverse of
"transaction debits account"), HOLDS is Account -> Card, LOGGED_IN is Account -> LoginEvent (inferred).
"""
VERTICES = {
    "Person": "a customer of the bank (an individual or organisation that owns accounts)",
    "Account": "a deposit or current/savings account held at the bank",
    "Transaction": "one movement of money: the payment actually executed or posted, not the request, the ledger line or a return",
    "Beneficiary": "an external payee/counterparty that a transaction pays",
    "Device": "a customer access device (phone, browser, terminal). NOT a bank-issued payment card",
    "IPAddress": "a network address a login or payment came from",
    "LoginEvent": "an authentication / sign-on event",
    "Card": "a payment card issued by the bank",
    "Merchant": "a merchant at which a card was used",
    "InvestigationCase": "an internal fraud or customer case/investigation record (not a model score or a block flag)",
}
EDGES = {  # name: (from concept, to concept, meaning)
    "OWNS": ("Person", "Account", "person owns / is a holder of the account"),
    "INITIATED": ("Account", "Transaction", "the account the money was debited from"),
    "PAYS_TO_ACCOUNT": ("Transaction", "Account", "the account the money was credited to (held at this bank)"),
    "PAYS": ("Transaction", "Beneficiary", "the external payee of the transaction"),
    "FROM_DEVICE": ("Transaction", "Device", "device the payment was made from"),
    "FROM_IP": ("Transaction", "IPAddress", "address the payment was made from"),
    "AT": ("Transaction", "Merchant", "merchant of a card payment"),
    "VIA": ("Transaction", "Card", "card used for the payment"),
    "HOLDS": ("Account", "Card", "account that a card is issued on"),
    "LOGGED_IN": ("Account", "LoginEvent", "account (via its holder) that a login belongs to"),
    "LOGIN_FROM_DEVICE": ("LoginEvent", "Device", "device used to log in"),
    "LOGIN_FROM_IP": ("LoginEvent", "IPAddress", "address used to log in"),
    "INVESTIGATED_IN": ("Account", "InvestigationCase", "case that concerns the account"),
}
ATTRIBUTES = {
    "Transaction.amount": "settled amount of the payment (not the pre-FX instructed amount)",
    "Transaction.timestamp": "when the payment happened (date and time of day if available)",
    "Transaction.channel": "how the payment was made (service level, mechanism, transaction type code)",
    "Account.open_date": "when the account was opened",
    "Account.status": "account status or restriction",
    "Account.kyc_score": "a numeric KYC/risk score for the account",
    "Person.anonymized_ssn_hash": "hash of the person's national identity number",
    "Person.kyc_verified_at": "when the person's KYC was last verified or reviewed",
    "Beneficiary.bank_identifier": "bank code / BIC / sort code of the beneficiary's bank",
    "Beneficiary.name_hash": "hash of the beneficiary's name",
    "InvestigationCase.status": "status of the case",
    "account_under_investigation": "flag or relationship showing the account is under investigation",
}
KINDS = ("exact", "approximate", "unmapped")
