FROM postgres:18-bookworm

RUN install -d -m 0700 -o postgres -g postgres /backups
COPY backup.sh /usr/local/bin/adify-backup
USER postgres
ENTRYPOINT ["bash", "/usr/local/bin/adify-backup"]
CMD ["schedule"]
