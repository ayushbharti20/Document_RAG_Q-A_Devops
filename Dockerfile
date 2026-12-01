# Lightweight Python image suited for CPU-only cloud VMs
FROM python:3.11-slim

# Prevent Python from writing .pyc files and buffer stdout/stderr for Docker logs
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install Python dependencies first so Docker caches this layer unless requirements change
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Create a non-root user and group for safer container execution
RUN groupadd --system appgroup && \
    useradd --system --gid appgroup --create-home appuser

# Copy application source code, create upload dir, and give ownership to non-root user
COPY app ./app
RUN mkdir -p /app/uploads && \
    chown -R appuser:appgroup /app

# Switch to the non-root user before starting the server
USER appuser

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
