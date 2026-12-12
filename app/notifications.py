from app.config import currency_label


def format_summary(group_name, transfers):
    if not transfers:
        return group_name + " is settled"
    currency = currency_label()
    payments = [
        f"{transfer['from']} pays {transfer['to']} {currency} {transfer['amount']}"
        for transfer in transfers
    ]
    return " | ".join([group_name, *payments])
