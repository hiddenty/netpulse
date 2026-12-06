# HostMemoryLow (warning)

**Meaning.** The lab host (`$DEVICE`, from sysmon) has had less than 10% of
memory available (MemAvailable / MemTotal) for 5 minutes. Below that the
kernel starts swapping or killing processes (OOM).

**First three commands**
```bash
free -m
docker stats --no-stream --format "{{.Name}} {{.MemUsage}} {{.MemPerc}}"
ps -eo pid,rss,comm --sort=-rss | head -n 10
```

**Likely causes**
- The three SR Linux containers (each needs ~1 GB or more).
- WSL's memory limit too low for the lab (`.wslconfig` `memory=` on Windows).
- A runaway process on the host (top of the `ps` list).
