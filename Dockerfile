FROM python:3.12-slim@sha256:229a2c5bfa27522db7815ea81f9bed70af17ccb9de9fc7ad142b1877b5830d36 AS llama-build
# Runtime CPU fixado (b6500), compilado para a mesma libc da imagem final.
RUN apt-get update && apt-get install -y --no-install-recommends cmake g++ make ca-certificates \
    && rm -rf /var/lib/apt/lists/*
ADD https://github.com/ggml-org/llama.cpp/archive/a7a98e0fffed794396b3fbad4dcdbbc184963645.tar.gz /tmp/llama.tar.gz
RUN mkdir /llama && tar -xzf /tmp/llama.tar.gz -C /llama --strip-components=1 \
    && cmake -S /llama -B /llama/build -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=OFF \
       -DGGML_OPENMP=OFF -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_SERVER=OFF \
    && cmake --build /llama/build --config Release -j 2 --target llama-cli

FROM python:3.12-slim@sha256:229a2c5bfa27522db7815ea81f9bed70af17ccb9de9fc7ad142b1877b5830d36
COPY --from=llama-build /llama/build/bin/ /opt/llama/
COPY --from=llama-build /llama/LICENSE /opt/llama/LICENSE

# OMP_NUM_THREADS=4 e apenas o padrao da imagem; o Compose o define a partir de WHISPER_BOX_CPUS.
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src \
    OMP_NUM_THREADS=4 HF_HUB_DISABLE_TELEMETRY=1 LD_LIBRARY_PATH=/opt/llama
WORKDIR /app
COPY requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock && pip check
COPY src ./src
COPY tests ./tests
COPY whisper-box.py ./
# Rótulo com o digest do código (calculado por whisper-box.py); o doctor detecta imagem defasada.
ARG SOURCE_DIGEST=unknown
LABEL whisper-box.source-digest=$SOURCE_DIGEST
ENTRYPOINT ["python", "-m", "whisper_box"]
CMD ["worker"]
