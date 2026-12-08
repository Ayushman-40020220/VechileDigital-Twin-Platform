FROM python:3.12-slim
WORKDIR /app
COPY simulator.py .
ENV API_BASE=http://backend:8000
ENV PYTHONUNBUFFERED=1
CMD ["python", "-u", "simulator.py"]
