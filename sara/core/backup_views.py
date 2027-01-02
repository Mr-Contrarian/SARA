"""Setup > Backups (stage 4a6 2.4): the backup folder, the newest backups, Back up now, the doctor's results.
Admin only (the same permission as the audit log). Restore is command-line only."""
from django.contrib import messages
from django.shortcuts import redirect, render

from . import backup, doctor
from .roles import require_perm

SHOWN = 10


@require_perm("core.view_auditentry")
def backups(request):
    if request.method == "POST":
        try:
            path = backup.create_backup()
            messages.success(request, f"Backed up to {path} ({path.stat().st_size / 1024 ** 2:.1f} MB).")
        except backup.BackupError as exc:
            messages.error(request, str(exc))
        return redirect(request.path)
    folder = backup.backup_dir()
    files = [{"name": p.name, "size_mb": p.stat().st_size / 1024 ** 2, "modified": p.stat().st_mtime}
             for p in backup.list_backups(folder)[:SHOWN]]
    from datetime import datetime

    for f in files:
        f["modified"] = datetime.fromtimestamp(f["modified"])
    checks = [{"name": n, "ok": ok, "message": m} for n, ok, m in doctor.run_checks()]
    return render(request, "sara/backups.html", {"folder": folder, "files": files, "checks": checks})
