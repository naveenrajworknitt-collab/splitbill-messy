from app.currency_utils import PAISE_PER_RUPEE, format_paise, parse_paise
from app.models import transfer_payload


def balances_for(expenses, members):
    balances = dict.fromkeys(members, 0)
    for expense in expenses:
        amount = parse_paise(expense["amount"])
        participants = expense["participants"] or members
        rupees, leftover_paise = divmod(amount, PAISE_PER_RUPEE)
        whole_share, extra_rupees = divmod(rupees, len(participants))
        balances[expense["payer"]] += amount
        for index, person in enumerate(participants):
            share = whole_share * PAISE_PER_RUPEE
            if index < extra_rupees:
                share += PAISE_PER_RUPEE
            elif index == extra_rupees:
                # Carry the sub-rupee remainder forward in participant order.
                share += leftover_paise
            balances[person] -= share
    return balances


def settle(expenses, members):
    balances = balances_for(expenses, members)
    debtors = sorted((-amount, name) for name, amount in balances.items() if amount < 0)
    creditors = sorted((amount, name) for name, amount in balances.items() if amount > 0)
    transfers = []
    i = 0
    j = 0
    while i < len(debtors) and j < len(creditors):
        owed, debtor = debtors[i]
        due, creditor = creditors[j]
        paid = min(owed, due)
        transfers.append(transfer_payload(debtor, creditor, format_paise(paid)))
        owed -= paid
        due -= paid
        debtors[i] = (owed, debtor)
        creditors[j] = (due, creditor)
        if owed <= 0:
            i += 1
        if due <= 0:
            j += 1
    return transfers
