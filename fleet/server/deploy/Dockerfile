FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends openssl ca-certificates \
  && rm -rf /var/lib/apt/lists/* \
  && useradd --system --create-home --home-dir /var/lib/nido-fleet-server --shell /usr/sbin/nologin nido-fleet

WORKDIR /opt/nido-fleet
COPY fleet/ /opt/nido-fleet/fleet/
RUN chown -R nido-fleet:nido-fleet /opt/nido-fleet /var/lib/nido-fleet-server

USER nido-fleet
EXPOSE 18443
ENV NIDO_FLEET_DATA_DIR=/var/lib/nido-fleet-server

ENTRYPOINT ["python3", "/opt/nido-fleet/fleet/server/server.py"]
CMD ["serve", "--host", "0.0.0.0", "--port", "18443"]
