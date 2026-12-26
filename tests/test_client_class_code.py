"""Stage 3b-1 3.3: client classification codes."""
import pytest
from django.db import IntegrityError, transaction
from django.test import Client as HttpClient
from django.urls import reverse
from django.contrib.auth import get_user_model

from sara.core.models import AssetClass, Client, ClassGroup, ClientClassCode

pytestmark = pytest.mark.django_db


def world():
    client = Client.objects.create(name="Code Client", code="CCC")
    group = ClassGroup.objects.filter(parent__isnull=True).first()
    cls = AssetClass.objects.create(group=group, name="Code Class")
    return client, group, cls


def test_exactly_one_of_group_or_class():
    client, group, cls = world()
    for kwargs in ({"class_group": group, "asset_class": cls}, {}):
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                ClientClassCode.objects.create(client=client, code="X", **kwargs)
    ClientClassCode.objects.create(client=client, class_group=group, code="G1")
    ClientClassCode.objects.create(client=client, asset_class=cls, code="C1")
    assert ClientClassCode.objects.count() == 2


def test_unique_per_client_and_target_but_not_across_clients():
    client, group, cls = world()
    other = Client.objects.create(name="Other", code="OOO")
    ClientClassCode.objects.create(client=client, class_group=group, code="G1")
    ClientClassCode.objects.create(client=client, asset_class=cls, code="C1")
    for kwargs in ({"class_group": group}, {"asset_class": cls}):
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                ClientClassCode.objects.create(client=client, code="DUP", **kwargs)
    ClientClassCode.objects.create(client=other, class_group=group, code="G1")  # another client may reuse it


def test_codes_go_with_their_client_and_admin_lists_them():
    client, group, cls = world()
    ClientClassCode.objects.create(client=client, class_group=group, code="G1")
    user = get_user_model().objects.create_superuser("adm", "a@example.invalid", "pw")
    http = HttpClient()
    http.force_login(user)
    assert http.get(reverse("admin:core_clientclasscode_changelist")).status_code == 200
    assert "Client class codes" in http.get("/").content.decode()
    client.delete()
    assert ClientClassCode.objects.count() == 0
