# HYR-16: OpenClaw VM reboots daily at about 21:52, cause unknown

- **Severity:** Low-Medium
- **Status:** Open
- **Component:** the bot VM (VM and its host); found while working on HYR-10

## Impact
Every reboot clears `/tmp` (agent logs lost unless pulled, see HYR-10), ends the running agent session, and leaves a gap in the Tool-call monitor.
The hourly pull limits the loss to about an hour of logs. A question asked around 21:52 can fail with no explanation.

## Description
Uptime showed boots at 21:52 on 2026-10-29 and 10-30; the pulled log copies show a new incarnation of the log every day since (through 2026-11-14), so the
reboot appears to be daily. Not known whether it is intended: candidates are a cron job or systemd timer inside the VM, unattended upgrades, or a
schedule on the hypervisor. Only read access (`ragr`, config summary) exists from the desktop, so the VM itself cannot be inspected from here.

## Proposed fix
1. Owner checks on the VM (read-only commands): `last -x reboot | head`, `systemctl list-timers --all`, `sudo crontab -l; crontab -l; ls /etc/cron.*`,
   `journalctl -b -1 | tail -30` (what shut it down), `grep -i reboot /var/log/unattended-upgrades/*`, and the hypervisor's schedule.
2. If unintended, remove the cause; if intended, move it to a time when nobody asks questions and document it in `Doc/Runbooks/vm-frozen-or-rebooted.md`.
3. `triage.sh` `check_reboot` text updated accordingly.

## Acceptance
The cause is identified and written down here; either the daily reboot stops, or it is documented as intended with its time.

## Related
HYR-10, `Doc/Runbooks/vm-frozen-or-rebooted.md`.
