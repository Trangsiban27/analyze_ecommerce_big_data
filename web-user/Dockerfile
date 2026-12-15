FROM node:22-alpine AS build
WORKDIR /app/web-user
COPY web-user/package*.json ./
RUN npm ci && ln -s web-user/node_modules /app/node_modules
COPY web/src /app/web/src
COPY web-user ./
RUN npm run build

FROM nginx:1.27-alpine
COPY infra/commerce/frontend.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/web-user/dist /usr/share/nginx/html
