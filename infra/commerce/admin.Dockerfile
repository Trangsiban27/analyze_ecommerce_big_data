FROM node:22-alpine AS build
WORKDIR /app
COPY web/package*.json ./
RUN npm ci
COPY web/ ./
ENV VITE_COMMERCE=true VITE_API_BASE_URL=/api/admin/analytics
RUN npm run build -- --base=/admin/

FROM nginx:1.27-alpine
COPY infra/commerce/frontend.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
