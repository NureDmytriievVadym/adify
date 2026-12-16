# Development image: source is copied in, then Compose Watch keeps it in sync.
FROM node:24-bookworm-slim AS source
RUN npm install --global npm@12.0.2
WORKDIR /app
COPY package.json package-lock.json ./
COPY frontend/package.json ./frontend/package.json
RUN npm ci --ignore-scripts
COPY eslint.config.js .prettierrc.json .prettierignore ./
COPY frontend ./frontend

FROM source AS build
RUN npm run build --workspace @adify/web

FROM node:24-bookworm-slim AS production
WORKDIR /app
COPY package.json package-lock.json ./
COPY frontend/package.json ./frontend/package.json
RUN npm ci --omit=dev --ignore-scripts
WORKDIR /app/frontend
COPY --from=build /app/frontend/build ./build
ENV NODE_ENV=production
ENV HOST=0.0.0.0
ENV PORT=3000
EXPOSE 3000
USER node
CMD ["node", "build/index.js"]

FROM source AS development
EXPOSE 5173
CMD ["npm", "run", "dev", "--workspace", "@adify/web"]
