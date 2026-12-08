FROM python:3.14.10-alpine

ARG APP_VERSION=0.0.0-alpha

WORKDIR /app

COPY requirements.txt requirements.txt
RUN pip3 install -r requirements.txt

COPY . .

ENV APP_VERSION=$APP_VERSION

CMD [ "gunicorn", "-w", "1", "-b", "0.0.0.0", "app:create_app()" ]