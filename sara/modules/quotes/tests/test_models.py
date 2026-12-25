import pytest
from django.db import IntegrityError, transaction

from sara.core.tests.helpers import make_contract
from sara.modules.quotes import api
from sara.modules.quotes.models import Quote, QuoteLine

pytestmark = pytest.mark.django_db


def test_statuses():
    assert api.quote_statuses() == ["draft", "issued", "approved", "rejected", "expired"]


def test_number_unique_per_contract_and_line_cascade():
    contract = make_contract()
    quote = Quote.objects.create(contract=contract, number="Q1")
    with pytest.raises(IntegrityError), transaction.atomic():
        Quote.objects.create(contract=contract, number="Q1")
    Quote.objects.create(contract=make_contract(), number="Q1")
    QuoteLine.objects.create(quote=quote, kind="labour", unit_price=10)
    quote.delete()
    assert QuoteLine.objects.count() == 0
