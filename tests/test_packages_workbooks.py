"""Stage 4d fix 3 (brief section 4 item 4): a client's setup moved through a setup file gives the same round workbook.

One database. A client's register is imported from the scenario's register file and a round workbook generated. The
client setup and the definitions are exported; the client, its assets and the classes it used are deleted; the files
are imported; the assets are re-created with the register import using the mapping that came back from the file; the
same round is planned. The two workbooks go through the golden normaliser and must be equal: any difference is a bug."""
import datetime
import io
import json

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db.models import ProtectedError

from sara.core.models import Asset, AssetClass, ClassGroup, Client, Contract, Frequency, Location, Site
from sara.core.models import SeverityLevel, SeverityScale
from sara.core.packages import CLIENT, DEFINITIONS
from sara.modules.class_library import api as class_api
from sara.modules.packages import engine
from sara.modules.packages import format as fmt
from sara.modules.register_import import importer
from sara.modules.register_import.models import ImportRun
from sara.modules.register_import.reader import read
from sara.modules.rounds import api as rounds_api
from sara.modules.rounds.normalise import workbook_to_json
from sara.modules.work_order_rules import api as rules_api
from tests.e2e.test_round_trip import REGISTER_ASSIGN, REGISTER_FIXTURE

pytestmark = pytest.mark.django_db(transaction=True)


def build_client():
    client = Client.objects.create(code="MOVE", name="Moving Client")
    contract = Contract.objects.create(client=client, name="Moving contract", number="MV-1",
                                       start_date=datetime.date(2026, 1, 1))
    scale = SeverityScale.objects.create(name="Moving scale", contract=contract)
    for n, name in enumerate(("Critical", "Major", "Minor"), start=1):
        SeverityLevel.objects.create(scale=scale, rank=n, name=name)
    site = Site.objects.create(client=client, code="MV-S1", name="Moving Site", address="1 Example Street",
                               level1_name="Building", level2_name="Floor", level3_name="Area", level4_name="Room")
    class_api.copy_presets_to_site(site.pk)
    f6 = Frequency.objects.get(code="6M")
    for sub in ("Intruder Detection", "Access Control", "CCTV"):
        group = ClassGroup.objects.get(name=sub, parent__isnull=True)
        rules_api.upsert_rule(contract_id=contract.pk, site_id=site.pk, class_group_id=group.pk, frequency_id=f6.pk,
                              valid_from=datetime.date(2026, 1, 1), client_wo=f"C-{sub[:3].upper()}",
                              contractor_wo=f"K-{sub[:3].upper()}")
    return site


def import_register(web, site):
    """The register import through its screens, the way a coordinator does it; returns the plan it imported."""
    resp = web.post("/register-import/new/", {"site": site.pk, "file": SimpleUploadedFile(
        REGISTER_FIXTURE.name, REGISTER_FIXTURE.read_bytes())})
    run_id = int(resp["Location"].strip("/").split("/")[-2])
    headings = read(REGISTER_FIXTURE.read_bytes(), "Site Register", 3).headings
    post = {"action": "save", "heading_row": 3, "name": "Move register", "gap_text": "-", "n": len(headings),
            "repeated_barcodes": "substitute", "substitute_column": "Asset Ref"}
    for i, h in enumerate(headings):
        post[f"heading-{i}"], post[f"target-{i}"] = h, REGISTER_ASSIGN[h]
    page = web.get(f"/register-import/{run_id}/map/", {"heading_row": 3})
    saved = {r["heading"]: r["target"] for r in [*page.context["rows"], *page.context["ignored_rows"]]}
    assert web.post(f"/register-import/{run_id}/map/", post).status_code == 302
    run = ImportRun.objects.get(pk=run_id)
    _sheet, plan = importer.plan_for(run)
    return run, plan, saved


def finish_first_import(web, run, plan):
    """The first import has classes and a condition answer to resolve; a re-import after the setup file has none."""
    camera = AssetClass.objects.get(name="Demo Fixed Camera")
    cctv = ClassGroup.objects.get(name="CCTV", parent__isnull=True)
    web.post(f"/register-import/{run.pk}/resolve/", {
        "n_classes": 2, "n_items": 1, "n_makes": 0,
        "c0_key": "cctv|fixed cammera", "c0_action": "use", "c0_class": camera.pk, "c0_text": "Fixed Cammera",
        "c1_key": "cctv|demo thermal camera", "c1_action": "create", "c1_name": "Demo Thermal Camera",
        "c1_group": cctv.pk, "c1_text": "Demo Thermal Camera",
        "i0_key": "condition|6", "i0_action": "use", "i0_value": "5", "i0_text": "6", "next": "1"})
    assert web.post(f"/register-import/{run.pk}/preview/", {"action": "import", "skip_errors": "1"}).status_code == 302


def round_workbook(site):
    contract = site.client.contracts.get()
    rid = rounds_api.plan_round(site.pk, contract.pk, "MV 2027", ["6M"], datetime.date(2027, 3, 1),
                                datetime.date(2027, 3, 31))
    (cid,) = rounds_api.allocate(rid, [{"technicians": [], "by": "all"}])
    return rounds_api.generate(cid)


def purge(obj, depth=0):
    """Delete `obj` and whatever protects it, children first (a client's setup is a chain of protected rows)."""
    assert depth < 8
    try:
        obj.delete()
    except ProtectedError as e:
        for child in list(e.protected_objects):
            purge(child, depth + 1)
        obj.delete()


def package_of(layer, scope):
    keys = [k for k, p in engine.providers().items() if p.layer == layer]
    return fmt.read(engine.build(keys, name="Move", layer=layer, scope=scope))


def test_a_client_moved_through_its_setup_file_generates_the_same_round_workbook(settings, tmp_path, client):
    settings.MEDIA_ROOT = tmp_path / "media"
    call_command("sara_demo", "--seed", "1", stdout=io.StringIO())
    admin = get_user_model().objects.create_user("move_admin")
    admin.groups.add(Group.objects.get(name="Admin"))
    client.force_login(admin)
    site = build_client()

    run, plan, _saved = import_register(client, site)
    finish_first_import(client, run, plan)
    assets = Asset.objects.filter(site=site).count()
    assert assets > 30
    before = round_workbook(site)

    scope = {"client": "MOVE"}
    definitions, setup = package_of(DEFINITIONS, None), package_of(CLIENT, scope)
    assert setup.sections["register_import_mappings"] and setup.sections["client_class_codes"]

    # the classes this client uses that nothing else uses (the import created one: Demo Thermal Camera)
    used = list(AssetClass.objects.filter(assets__site=site).exclude(assets__site__client__code="DEMO")
                .exclude(rate_lines__contract__client__code="DEMO").values_list("pk", flat=True).distinct())
    assert used
    rounds_api.delete_site_rounds(site.pk)
    Asset.objects.filter(site__client__code="MOVE").delete()
    Location.objects.filter(site__client__code="MOVE").delete()
    purge(Client.objects.get(code="MOVE"))
    AssetClass.objects.filter(pk__in=used).delete()
    assert not Site.objects.filter(code="MV-S1").exists() and not AssetClass.objects.filter(pk__in=used).exists()

    engine.apply(definitions)
    engine.apply(setup)
    site = Site.objects.get(code="MV-S1")
    assert not Asset.objects.filter(site=site).exists()

    run, plan, saved = import_register(client, site)
    assert saved == REGISTER_ASSIGN  # the mapping that came back from the file, as the screen shows it
    assert not plan.unresolved and not plan.pending_classes and not plan.pending_items
    assert client.post(f"/register-import/{run.pk}/preview/", {"action": "import", "skip_errors": "1"}).status_code == 302
    assert Asset.objects.filter(site=site).count() == assets
    after = round_workbook(site)

    assert json.dumps(workbook_to_json(after), indent=1, sort_keys=True) == json.dumps(
        workbook_to_json(before), indent=1, sort_keys=True)
