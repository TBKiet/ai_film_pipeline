FROM pytorch/pytorch:2.8.0-cuda12.8-cudnn9-runtime

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    COMFYUI_DIR=/opt/ComfyUI \
    VIENEU_VENV=/opt/vieneu-venv \
    DATA_MODELS_DIR=/data/models \
    VAULT_RAMDISK_DIR=/dev/shm/vault_loras

RUN apt-get update && apt-get install -y --no-install-recommends \
    git curl wget ca-certificates unzip \
    ffmpeg espeak-ng openssh-server \
    libgl1 libglib2.0-0 \
    && curl -fsSL https://rclone.org/install.sh | bash \
    && mkdir -p /var/run/sshd \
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

# Tạo sẵn cây thư mục models & cấu hình extra_model_paths.yaml (RAM-disk vault + base models)
RUN mkdir -p \
        "${DATA_MODELS_DIR}/diffusion_models" \
        "${DATA_MODELS_DIR}/base_loras" \
        "${DATA_MODELS_DIR}/text_encoders" \
        "${DATA_MODELS_DIR}/clip_vision" \
        "${DATA_MODELS_DIR}/vae" \
        "${DATA_MODELS_DIR}/audio/vieneu_tts_v3" \
        "${DATA_MODELS_DIR}/audio/mmaudio" \
    && printf '%s\n' \
        'vnfilm_vault:' \
        '  base_path: /' \
        '  loras: /dev/shm/vault_loras' \
        '' \
        'vnfilm_base_models:' \
        '  base_path: /data/models' \
        '  diffusion_models: diffusion_models' \
        '  unet: diffusion_models' \
        '  loras: base_loras' \
        '  text_encoders: text_encoders' \
        '  clip: text_encoders' \
        '  clip_vision: clip_vision' \
        '  vae: vae' \
        > "${COMFYUI_DIR}/extra_model_paths.yaml"

COPY scripts/ /opt/vnfilm/scripts/
COPY workflows/ /opt/vnfilm/workflows/
COPY models_manifest.json /opt/vnfilm/models_manifest.json
RUN chmod +x /opt/vnfilm/scripts/*.sh

# Tuyệt đối KHÔNG expose public 8188 — luôn kết nối qua SSH Port Forwarding
# Dùng /bin/bash mặc định để Vast.ai SSH mode boot sạch (credentials R2 luôn stream qua SSH env khi chạy bootstrap.sh)
WORKDIR /opt/ComfyUI
CMD ["/bin/bash"]
