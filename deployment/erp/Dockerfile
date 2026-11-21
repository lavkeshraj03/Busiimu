# The pinned upstream runtime is the compatibility boundary for the workspace.
FROM odoo:19.0-20261112

USER root
RUN install -d -o odoo -g odoo /var/lib/busiimu /mnt/busiimu-addons
COPY erp.conf /etc/busiimu/erp.conf
COPY --chmod=755 busiimu-erp /usr/local/bin/busiimu-erp
COPY bootstrap.py setup.sh /opt/busiimu/
ENV ODOO_RC=/etc/busiimu/erp.conf

USER odoo
ENTRYPOINT ["/usr/local/bin/busiimu-erp"]
CMD ["serve"]
