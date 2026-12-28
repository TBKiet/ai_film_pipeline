FROM pytorch/pytorch:2.8.0-cuda12.8-cudnn9-runtime

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    COMFYUI_DIR=/opt/ComfyUI \
    VIENEU_VENV=/opt/vieneu-venv \
    DATA_MODELS_DIR=/data/models \
    VAULT_RAMDISK_DIR=/dev/shm/vault_loras

RUN apt-get update && apt-get install -y --no-install-recommends \
    git curl wget ca-certificates unzip \
    ffmpeg espeak-ng rclone openssh-server \
    libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# ComfyUI Headless (Inference engine nội bộ, chỉ bind 127.0.0.1:8188; giữ nguyên torch==2.8.0+cu128)
RUN git clone --depth 1 https://github.com/comfyanonymous/ComfyUI.git "${COMFYUI_DIR}" \
    && python -c "import torch; print(f'torch=={torch.__version__}')" > /tmp/torch_constraint.txt \
    && pip install --no-cache-dir -c /tmp/torch_constraint.txt -r "${COMFYUI_DIR}/requirements.txt" \
    && pip install --no-cache-dir -c /tmp/torch_constraint.txt \
        huggingface_hub hf_transfer boto3 cryptography pydantic pyyaml open_clip_torch torchdiffeq

# Venv tách biệt cho VieNeu-TTS v3 Turbo (tránh xung đột phiên bản transformers / huggingface-hub với ComfyUI)
RUN python -m venv "${VIENEU_VENV}" \
    && "${VIENEU_VENV}/bin/pip" install --no-cache-dir --upgrade pip \
    && "${VIENEU_VENV}/bin/pip" install --no-cache-dir "vieneu>=3.9.2" soundfile

# Custom nodes phục vụ Wan 2.2, MMAudio & Video I/O
RUN mkdir -p "${COMFYUI_DIR}/custom_nodes" \
    && git clone --depth 1 https://github.com/kijai/ComfyUI-WanVideoWrapper.git "${COMFYUI_DIR}/custom_nodes/ComfyUI-WanVideoWrapper" \
    && git clone --depth 1 https://github.com/kijai/ComfyUI-MMAudio.git "${COMFYUI_DIR}/custom_nodes/ComfyUI-MMAudio" \
    && git clone --depth 1 https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite.git "${COMFYUI_DIR}/custom_nodes/ComfyUI-VideoHelperSuite"

# Huấn luyện Image LoRA (ai-toolkit) & Video LoRA Wan 2.2 (musubi-tuner)
RUN git clone --depth 1 https://github.com/ostris/ai-toolkit.git /opt/ai-toolkit \
    && git clone --depth 1 https://github.com/kohya-ss/musubi-tuner.git /opt/musubi-tuner

COPY scripts/ /opt/vnfilm/scripts/
COPY workflows/ /opt/vnfilm/workflows/
COPY models_manifest.json /opt/vnfilm/models_manifest.json
RUN chmod +x /opt/vnfilm/scripts/*.sh

# Tuyệt đối KHÔNG expose public 8188 — luôn kết nối qua SSH Port Forwarding
WORKDIR /opt/ComfyUI
CMD ["/opt/vnfilm/scripts/bootstrap.sh"]
