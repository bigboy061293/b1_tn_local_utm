# Tiêu đề cổng vào gắn cho B1. proxy_set_header đè tiêu đề cùng tên do máy khách gửi.
proxy_set_header Host $host;
proxy_set_header X-Forwarded-For $remote_addr;
proxy_set_header X-Forwarded-Proto https;
proxy_set_header X-B1-TLS-Version $ssl_protocol;
proxy_set_header X-B1-Client-Verify $ssl_client_verify;
proxy_set_header X-B1-Client-Subject $ssl_client_s_dn;
