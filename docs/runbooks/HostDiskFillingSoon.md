# HostDiskFillingSoon (warning)

**Meaning.** At the growth rate of the last 6 hours, the lab host's root
filesystem (`$DEVICE`, from sysmon) is projected to be full within 24 hours.

**First three commands**
```bash
df -h /
du -sh data/prometheus data/alerts /var/log/sysmon 2>/dev/null
docker system df
```

**Likely causes**
- Prometheus TSDB growth (capped at 2 GB / 15 days by the retention flags;
  growth beyond that points elsewhere).
- Container images and build cache (`docker system df`; prune only after
  checking what it would delete).
- sysmon log not rotating (`ls -l /var/log/sysmon`; logrotate runs daily).
