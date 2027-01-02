"""Stage 4b-1 section 2.8: find a task list, edit its tasks on the shell."""
import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from sara.core.models import AssetClass, AuditEntry, ClassGroup, Frequency
from sara.core.tests.helpers import make_site
from sara.modules.class_library.models import TaskList

pytestmark = pytest.mark.django_db


def login(client, role="Coordinator"):
    user = get_user_model().objects.create_user(f"u-{role}", password="***")
    user.groups.add(Group.objects.get(name=role))
    client.force_login(user)


def post(client, url, **data):
    return client.post(url, data, HTTP_X_REQUESTED_WITH="fetch")


@pytest.fixture
def tl():
    cls = AssetClass.objects.create(name="TLS Class", group=ClassGroup.objects.create(name="TLS Group", order=902))
    freq = Frequency.objects.create(code="TLS6", months=6)
    return TaskList.objects.create(asset_class=cls, frequency=freq, tasks=["Clean", "Test", "Report"])


def test_search_and_filters(client, tl):
    login(client)
    site = make_site()
    other = TaskList.objects.create(asset_class=tl.asset_class, frequency=tl.frequency, site=site, tasks=["A"])
    body = client.get("/class-library/task-lists/").content.decode()
    assert "TLS Class" in body
    body = client.get(f"/class-library/task-lists/?site={site.pk}").content.decode()
    assert f"/task-lists/{other.pk}/" in body and f"/task-lists/{tl.pk}/" not in body
    body = client.get("/class-library/task-lists/?site=preset").content.decode()
    assert f"/task-lists/{tl.pk}/" in body and f"/task-lists/{other.pk}/" not in body
    body = client.get(f"/class-library/task-lists/?frequency={tl.frequency_id}&asset_class=999999").content.decode()
    assert "No task lists match." in body


def test_open_shows_tasks_in_order(client, tl):
    login(client)
    body = client.get(f"/class-library/task-lists/{tl.pk}/").content.decode()
    assert body.index('value="Clean"') < body.index('value="Test"') < body.index('value="Report"')
    assert client.get("/class-library/task-lists/999999/").status_code == 404


def test_add_edit_delete_task_and_audit(client, tl):
    login(client)
    url = f"/class-library/task-lists/{tl.pk}/"
    assert post(client, url, _action="add", text="  Photograph ").status_code == 200
    tl.refresh_from_db()
    assert tl.tasks == ["Clean", "Test", "Report", "Photograph"]
    assert post(client, url, _action="cell", pk=2, field="text", text="Functional test").status_code == 200
    tl.refresh_from_db()
    assert tl.tasks[1] == "Functional test"
    assert post(client, url, _action="delete", pk=1).status_code == 200
    tl.refresh_from_db()
    assert tl.tasks == ["Functional test", "Report", "Photograph"]
    assert AuditEntry.objects.filter(model="class_library.TaskList", object_id=str(tl.pk)).count() >= 3


def test_blank_task_refused_and_unchanged(client, tl):
    login(client)
    url = f"/class-library/task-lists/{tl.pk}/"
    assert post(client, url, _action="add", text="   ").status_code == 422
    assert post(client, url, _action="cell", pk=1, field="text", text="").status_code == 422
    tl.refresh_from_db()
    assert tl.tasks == ["Clean", "Test", "Report"]


def test_unknown_task_404(client, tl):
    login(client)
    assert post(client, f"/class-library/task-lists/{tl.pk}/", _action="delete", pk=9).status_code == 404


def test_move_reorders(client, tl):
    login(client)
    url = f"/class-library/task-lists/{tl.pk}/"
    assert post(client, url, _action="move", pk=3, dir="up").status_code == 200
    tl.refresh_from_db()
    assert tl.tasks == ["Clean", "Report", "Test"]


def test_viewer_reads_only(client, tl):
    login(client, "Viewer")
    assert client.get(f"/class-library/task-lists/{tl.pk}/").status_code == 200
    assert post(client, f"/class-library/task-lists/{tl.pk}/", _action="add", text="X").status_code == 403
    tl.refresh_from_db()
    assert len(tl.tasks) == 3
