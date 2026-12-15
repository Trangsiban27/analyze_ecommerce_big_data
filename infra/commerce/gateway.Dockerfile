FROM nginx:1.27-alpine
COPY infra/commerce/gateway.conf /etc/nginx/conf.d/default.conf
COPY infra/commerce/proxy-headers.conf /etc/nginx/includes/proxy-headers.conf
