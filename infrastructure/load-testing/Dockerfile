FROM python:3.12-slim
WORKDIR /load
RUN pip install --no-cache-dir locust==2.31.8 prometheus-client==0.21.1
COPY locustfile.py fixture.py safety.py /load/
ENTRYPOINT ["locust", "-f", "/load/locustfile.py"]
