FROM python:3.12-slim
WORKDIR /desk
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py staff.py index.html policies.txt test_agent.py ./
CMD ["uvicorn","app:app","--host","0.0.0.0","--port","8000"]
