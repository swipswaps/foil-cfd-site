FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 libglx-mesa0 libglib2.0-0 libxrender1 libxext6 curl xvfb ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py cfd_analysis.py hydrofoil_study.py gci_structured.py gci_stl.py gci_finite_wing.py job_retention.py geometry_adapter.py case_catalog.py forces_reader.py solver_diagnostics.py job_telemetry.py ./
COPY cases ./cases
RUN mkdir -p /app/jobs

EXPOSE 8000

HEALTHCHECK --interval=20s --timeout=4s --start-period=20s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8000/api/health || exit 1

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
