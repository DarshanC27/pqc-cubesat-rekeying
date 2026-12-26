# The one image of this project. Only this build step uses the internet.
FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f
COPY requirements.txt /opt/requirements.txt
# extra_ca is optional: some computers inspect web traffic and need their own root certificate here.
# It is used for this one step and does not stay in the image.
RUN --mount=type=secret,id=extra_ca,required=false set -e; \
    if [ -s /run/secrets/extra_ca ]; then \
      cat /etc/ssl/certs/ca-certificates.crt /run/secrets/extra_ca > /tmp/ca.pem; export PIP_CERT=/tmp/ca.pem; fi; \
    pip install --no-cache-dir --no-deps --require-hashes --only-binary=:all: -r /opt/requirements.txt; \
    rm -f /tmp/ca.pem
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /work
