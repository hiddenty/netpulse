# netpulse analysis runtime: Python + the pinned packages of requirements.txt.
# Built by `make report` / `make test-analysis` as netpulse/analysis:<tag in the
# Makefile>. The repo is bind-mounted at /work at run time, so code changes
# need no rebuild; only a requirements change does (bump the tag).
FROM python:3.14.2-slim-trixie

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --disable-pip-version-check --root-user-action=ignore \
      -r /tmp/requirements.txt

# Runs as the host user (make passes -u), who has no home in the image:
# matplotlib's font cache and pytest go to /tmp; no .pyc files in the repo.
ENV PYTHONDONTWRITEBYTECODE=1 MPLCONFIGDIR=/tmp/matplotlib HOME=/tmp MPLBACKEND=Agg
WORKDIR /work
