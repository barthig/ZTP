FROM python:3.12-slim AS build
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential ca-certificates cmake curl git libaec-dev libopenjp2-7-dev ninja-build \
    && rm -rf /var/lib/apt/lists/*
COPY scripts/build-eccodes.sh /usr/local/bin/build-eccodes
RUN sh /usr/local/bin/build-eccodes /tmp/eccodes-build /opt/eccodes

FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libaec0 libopenjp2-7 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=build /opt/eccodes /opt/eccodes
ENV ECCODES_DIR=/opt/eccodes \
    ECCODES_PYTHON_USE_FINDLIBS=1 \
    FINDLIBS_DISABLE_PACKAGE=1 \
    LD_LIBRARY_PATH=/opt/eccodes/lib
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && python -c "import eccodes; assert eccodes.codes_get_api_version() == '2.44.0'"
COPY weather weather
EXPOSE 8040
CMD ["python", "-m", "uvicorn", "weather.api:app", "--host", "0.0.0.0", "--port", "8040"]
