ARG BUILD_FROM
FROM ${BUILD_FROM}

RUN apk add --no-cache python3 py3-numpy py3-aiohttp ffmpeg

COPY app /app
COPY samples /app/samples
COPY run.sh /
RUN chmod a+x /run.sh

CMD [ "/run.sh" ]
