ARG NODE_BASE_IMAGE=node:24.0.0-bookworm-slim
ARG BABYBUDDY_BASE_IMAGE=lscr.io/linuxserver/babybuddy:version-v2.9.2

FROM ${NODE_BASE_IMAGE} AS assets
WORKDIR /src

COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund

COPY . .
RUN ./node_modules/.bin/gulp build \
    && mkdir /out \
    && tar \
        --exclude='./node_modules' \
        --exclude='./.git' \
        --exclude='./.venv*' \
        --exclude='./data' \
        -cf - . | tar -xf - -C /out

FROM ${BABYBUDDY_BASE_IMAGE}
ARG SOURCE_DATE_EPOCH=0

# pillow-heif wheels bundle libheif and register HEIC/HEIF decoding with Pillow.
RUN python -m pip install --no-cache-dir "pillow-heif==1.5.0"

# Keep the LinuxServer runtime, but replace the application source and assets
# with the reviewed Baby Buddy v2.9.2-derived snapshot built from package-lock.
COPY --from=assets --chown=abc:abc /out /app/www/public

WORKDIR /app/www/public
RUN SECRET_KEY=build-static-assets \
    python manage.py collectstatic --noinput --settings=babybuddy.settings.base
