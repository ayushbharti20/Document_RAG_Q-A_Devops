# Lightweight Python image suited for CPU-only x86-64 cloud VMs
FROM python:3.11-slim

# Prevent Python from writing .pyc files and buffer stdout/stderr for Docker logs
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install CPU-only PyTorch in its own cached layer from the PyTorch CPU wheel index
# so no multi-GB CUDA packages get pulled from PyPI.
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.5.1+cpu

# Install the remaining pinned dependencies from PyPI
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Create a non-root user and group for safer container execution
RUN groupadd --system appgroup && \
    useradd --system --gid appgroup --create-home appuser

# Copy application source code, create volume mount dirs, and give ownership to appuser
COPY app ./app
RUN mkdir -p /app/uploads /app/hf_cache && \
    chown -R appuser:appgroup /app

USER appuser

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
