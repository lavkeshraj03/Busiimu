"""Restore only the explicitly disposable integration database and compare persisted state."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from uuid import uuid4


def seed_module_witness():
    """Nonsecret fixtures verify both supported data versions, including category content."""
    import json
    import psycopg
    from busiimu_platform.module_engine.release import release_registry

    registry = release_registry(
        frozenset(
            {
                "0003_module_engine",
                "0004_workspace_notes",
                "0005_module_lifecycle",
                "0006_module_updates",
                "0007_workspace_notes_category",
            }
        )
    )
    url = os.environ["MIGRATION_DATABASE_URL"].replace(
        "postgresql+psycopg:", "postgresql:", 1
    )
    with psycopg.connect(url) as connection:
        assert connection.info.dbname == "busiimu_test"
        for version in ("0.1.0", "0.2.0"):
            package = registry.get("workspace_notes", version)
            actor, tenant, installation, operation, workspace, session = (
                uuid4() for _ in range(6)
            )
            connection.execute(
                """INSERT INTO identity.users
                (id,canonical_email,email,password_hash,status)
                VALUES(%s,%s,%s,'disabled-backup-fixture','disabled')""",
                (actor, f"{actor}@example.test", f"{actor}@example.test"),
            )
            connection.execute(
                """INSERT INTO tenancy.organizations
                (id,display_name,created_by,request_key,request_hash)
                VALUES(%s,'Disposable backup witness',%s,%s,'test-only')""",
                (tenant, actor, str(uuid4())),
            )
            connection.execute(
                """INSERT INTO tenancy.memberships(id,tenant_id,user_id,role)
                VALUES(%s,%s,%s,'owner')""",
                (uuid4(), tenant, actor),
            )
            connection.execute(
                """INSERT INTO module_engine.operations
                (id,tenant_id,actor_id,session_id,action,target,key,payload_hash,plan_hash,
                 release_fingerprint,plan,status,http_status,result,completed_at)
                VALUES(%s,%s,%s,%s,'install','workspace_notes',%s,'test-only','test-only',
                       %s,'{}','SUCCEEDED',201,'{}',now())""",
                (operation, tenant, actor, session, str(uuid4()), registry.fingerprint),
            )
            connection.execute(
                """INSERT INTO module_engine.installations
                (id,tenant_id,module_name,version,manifest_digest,package_digest,state,
                 configuration_version,configuration,revision)
                VALUES(%s,%s,'workspace_notes',%s,%s,%s,'INSTALLED',%s,%s,2)""",
                (
                    installation,
                    tenant,
                    version,
                    package.manifest.digest,
                    package.digest,
                    package.manifest.configuration_version,
                    json.dumps(package.manifest.defaults()),
                ),
            )
            connection.execute(
                """INSERT INTO module_engine.operation_items
                (tenant_id,operation_id,installation_id,position,desired,intent_revision)
                VALUES(%s,%s,%s,0,'{}',1)""",
                (tenant, operation, installation),
            )
            for handler in package.tenant_steps:
                connection.execute(
                    """INSERT INTO module_engine.applied_steps
                    (tenant_id,installation_id,step_id,version,checksum) VALUES(%s,%s,%s,%s,%s)""",
                    (
                        tenant,
                        installation,
                        handler.identifier,
                        version,
                        handler.digest(),
                    ),
                )
            connection.execute(
                """INSERT INTO workspace_notes.workspaces
                (id,tenant_id,installation_id,created_by) VALUES(%s,%s,%s,%s)""",
                (workspace, tenant, installation, actor),
            )
            connection.execute(
                """INSERT INTO workspace_notes.notes
                (id,tenant_id,workspace_id,title,body,category,created_by)
                VALUES(%s,%s,%s,'Backup witness','Disposable nonsecret test data',%s,%s)""",
                (
                    uuid4(),
                    tenant,
                    workspace,
                    "general" if version == "0.2.0" else None,
                    actor,
                ),
            )
            party, address = uuid4(), uuid4()
            connection.execute(
                """INSERT INTO contacts.parties
                (id,tenant_id,kind,display_name,is_customer,is_supplier,active)
                VALUES(%s,%s,'organization','Disposable Contacts witness',true,true,true)""",
                (party, tenant),
            )
            connection.execute(
                """INSERT INTO contacts.addresses
                (id,tenant_id,party_id,label,line1,country_code,active)
                VALUES(%s,%s,%s,'Office','1 Test Street','IN',true)""",
                (address, tenant, party),
            )
            connection.execute(
                """INSERT INTO contacts.command_receipts
                (tenant_id,actor_id,operation,key,request_hash,resource_id)
                VALUES(%s,%s,'address.created',%s,%s,%s)""",
                (tenant, actor, str(uuid4()), "a" * 64, address),
            )
            company, branch, unit, currency, tax, product, variant = (uuid4() for _ in range(7))
            connection.execute(
                """INSERT INTO organization.companies
                (id,tenant_id,code,display_name,active)
                VALUES(%s,%s,'WITNESS','Witness company',true)""",
                (company, tenant),
            )
            connection.execute(
                """INSERT INTO organization.branches
                (id,tenant_id,company_id,code,display_name,active)
                VALUES(%s,%s,%s,'OFFICE','Witness branch',true)""",
                (branch, tenant, company),
            )
            connection.execute(
                """INSERT INTO reference_data.units
                (id,tenant_id,code,display_name,symbol,active)
                VALUES(%s,%s,'EA','Each','ea',true)""",
                (unit, tenant),
            )
            connection.execute(
                """INSERT INTO reference_data.currencies
                (id,tenant_id,code,display_name,minor_units,active)
                VALUES(%s,%s,'INR','Indian Rupee',2,true)""",
                (currency, tenant),
            )
            connection.execute(
                """INSERT INTO reference_data.tax_references
                (id,tenant_id,code,display_name,jurisdiction,active)
                VALUES(%s,%s,'WITNESS','Witness classification','IN',true)""",
                (tax, tenant),
            )
            connection.execute(
                """INSERT INTO catalogue.products
                (id,tenant_id,code,display_name,unit_id,tax_reference_id,active)
                VALUES(%s,%s,'WITNESS','Witness product',%s,%s,true)""",
                (product, tenant, unit, tax),
            )
            connection.execute(
                """INSERT INTO catalogue.variants
                (id,tenant_id,product_id,sku,display_name,attributes,active)
                VALUES(%s,%s,%s,'WITNESS-SKU','Witness variant','{"size":"Small"}',true)""",
                (variant, tenant, product),
            )
            commercial_product, commercial_variant = uuid4(), uuid4()
            connection.execute(
                """INSERT INTO catalogue.products
                (id,tenant_id,code,display_name,unit_id,active)
                VALUES(%s,%s,'COMMERCIAL','Commercial witness product',%s,true)""",
                (commercial_product, tenant, unit),
            )
            connection.execute(
                """INSERT INTO catalogue.variants
                (id,tenant_id,product_id,sku,display_name,attributes,active)
                VALUES(%s,%s,%s,'COMMERCIAL-SKU','Commercial witness variant','{}',true)""",
                (commercial_variant, tenant, commercial_product),
            )
            seed_commercial_witness(
                connection, tenant, party, company, branch, currency, commercial_variant
            )
            source = "5" * 64
            connection.execute(
                """INSERT INTO integrations.odoo_partner_map(tenant_id,source,external_id,party_id)
                 VALUES(%s,%s,1,%s)""", (tenant, source, party),
            )
            connection.execute(
                """INSERT INTO integrations.odoo_partner_imports
                 (id,tenant_id,source,start_cursor,end_cursor,imported,skipped,more)
                 VALUES(%s,%s,%s,0,1,1,0,false)""", (uuid4(), tenant, source),
            )
            document = uuid4()
            connection.execute(
                """INSERT INTO knowledge.documents
                (tenant_id,id,created_by,request_key,content_hash,filename,state)
                VALUES(%s,%s,%s,%s,%s,'witness.txt','ready')""",
                (tenant, document, actor, str(document), "a" * 64),
            )
            connection.execute(
                """INSERT INTO knowledge.chunks
                (tenant_id,document_id,ordinal,first_line,line_count,body)
                VALUES(%s,%s,1,1,1,'Disposable document witness')""",
                (tenant, document),
            )
            connection.execute(
                """INSERT INTO audit.events
                (id,tenant_id,actor_id,request_id,action,resource_id,outcome)
                VALUES(%s,%s,%s,'backup-witness','test.backup.witness',%s,'success')""",
                (uuid4(), tenant, actor, str(operation)),
            )



def seed_commercial_witness(connection, tenant, party, company, branch, currency, variant):
    lead, opportunity, quotation, order, warehouse, position, reservation, invoice, payment = (
        uuid4() for _ in range(9)
    )
    receivable, revenue, cash = (uuid4() for _ in range(3))
    purchase, purchase_line, purchase_receipt, inbound = (uuid4() for _ in range(4))
    statements = (
        ("""INSERT INTO crm.leads(id,tenant_id,display_name,party_id,active,qualified)
           VALUES(%s,%s,'Witness lead',%s,true,true)""", (lead, tenant, party)),
        ("""INSERT INTO crm.opportunities(id,tenant_id,display_name,lead_id,active,won)
           VALUES(%s,%s,'Witness opportunity',%s,true,true)""", (opportunity, tenant, lead)),
        ("""INSERT INTO sales.quotations
           (id,tenant_id,opportunity_id,customer_id,customer_name,company_id,branch_id,currency_id,
            currency_code,minor_units,amount)
           VALUES(%s,%s,%s,%s,'Witness customer',%s,%s,%s,'INR',2,5.25)""",
         (quotation, tenant, opportunity, party, company, branch, currency)),
        ("""INSERT INTO sales.quotation_lines
           (id,tenant_id,quotation_id,position,variant_id,sku,display_name,unit_code,
            quantity,unit_price,amount)
           VALUES(%s,%s,%s,1,%s,'COMMERCIAL-SKU','Commercial witness variant','EA',1,5.25,5.25)""",
         (uuid4(), tenant, quotation, variant)),
        ("""INSERT INTO sales.orders(id,tenant_id,quotation_id,state,version)
           VALUES(%s,%s,%s,'shipped',3)""", (order, tenant, quotation)),
        ("""INSERT INTO inventory.warehouses(id,tenant_id,company_id,code,display_name,active)
           VALUES(%s,%s,%s,'WITNESS','Warehouse',true)""", (warehouse, tenant, company)),
        ("""INSERT INTO inventory.positions(id,tenant_id,warehouse_id,variant_id,on_hand,reserved)
           VALUES(%s,%s,%s,%s,4,0)""", (position, tenant, warehouse, variant)),
        ("""INSERT INTO inventory.movements(id,tenant_id,position_id,kind,quantity)
           VALUES(%s,%s,%s,'receipt',5)""", (inbound, tenant, position)),
        ("""INSERT INTO inventory.movements(id,tenant_id,position_id,order_id,kind,quantity)
           VALUES(%s,%s,%s,%s,'shipment',-1)""", (uuid4(), tenant, position, order)),
        ("""INSERT INTO inventory.reservations(id,tenant_id,order_id,warehouse_id,state)
           VALUES(%s,%s,%s,%s,'shipped')""", (reservation, tenant, order, warehouse)),
        ("""INSERT INTO inventory.reservation_lines
           (id,tenant_id,reservation_id,position_id,quantity) VALUES(%s,%s,%s,%s,1)""",
         (uuid4(), tenant, reservation, position)),
    )
    for query, values in statements:
        connection.execute(query, values)
    connection.execute(
        """INSERT INTO purchase.orders
        (tenant_id,id,supplier_id,supplier_name,branch_id,company_id,warehouse_id,currency_id,
         currency_code,minor_units,amount,state,version)
        VALUES(%s,%s,%s,'Witness supplier',%s,%s,%s,%s,'INR',2,26.25,'received',3)""",
        (tenant, purchase, party, branch, company, warehouse, currency),
    )
    connection.execute(
        """INSERT INTO purchase.order_lines
        (tenant_id,order_id,id,position,variant_id,sku,display_name,unit_code,quantity,unit_price,amount)
        VALUES(%s,%s,%s,1,%s,'COMMERCIAL-SKU','Commercial witness variant','EA',5,5.25,26.25)""",
        (tenant, purchase, purchase_line, variant),
    )
    connection.execute(
        "INSERT INTO purchase.receipts (tenant_id,order_id,id) VALUES(%s,%s,%s)",
        (tenant, purchase, purchase_receipt),
    )
    connection.execute(
        """INSERT INTO purchase.receipt_lines
        (tenant_id,order_id,receipt_id,order_line_id,movement_id,quantity)
        VALUES(%s,%s,%s,%s,%s,5)""",
        (tenant, purchase, purchase_receipt, purchase_line, inbound),
    )
    for identifier, role, code in (
        (receivable, "receivable", "AR"), (revenue, "revenue", "REV"), (cash, "cash", "CASH"),
    ):
        connection.execute(
            """INSERT INTO accounting.accounts(id,tenant_id,company_id,role,code,display_name,active)
            VALUES(%s,%s,%s,%s,%s,%s,true)""",
            (identifier, tenant, company, role, code, code),
        )
    connection.execute(
        """INSERT INTO accounting.invoices
        (id,tenant_id,order_id,company_id,customer_id,customer_name,currency_id,currency_code,
         minor_units,amount,receivable_account_id)
        VALUES(%s,%s,%s,%s,%s,'Witness customer',%s,'INR',2,5.25,%s)""",
        (invoice, tenant, order, company, party, currency, receivable),
    )
    connection.execute(
        """INSERT INTO accounting.payments(id,tenant_id,invoice_id,amount) VALUES(%s,%s,%s,5.25)""",
        (payment, tenant, invoice),
    )
    for source, debit, credit in ((None, receivable, revenue), (payment, cash, receivable)):
        connection.execute(
            """INSERT INTO accounting.journals
            (id,tenant_id,invoice_id,company_id,payment_id,debit_account_id,credit_account_id,amount)
            VALUES(%s,%s,%s,%s,%s,%s,%s,5.25)""",
            (uuid4(), tenant, invoice, company, source, debit, credit),
        )
    for event_type, resource in (("sales.order.shipped", order), ("accounting.invoice.posted", invoice)):
        event = uuid4()
        connection.execute(
            """INSERT INTO events.outbox
             (id,tenant_id,event_type,schema_version,occurred_at,correlation_id,resource_id,
              state,attempts,published_at) VALUES(%s,%s,%s,1,now(),'backup-witness',%s,'published',1,now())""",
            (event, tenant, event_type, resource),
        )
        connection.execute(
            """INSERT INTO events.commercial_activity(id,tenant_id,event_type,resource_id,occurred_at)
             SELECT id,tenant_id,event_type,resource_id,occurred_at FROM events.outbox WHERE id=%s""",
            (event,),
        )


def main():
    if os.environ.get("POSTGRES_DB") != "busiimu_test":
        raise SystemExit("Backup rehearsal is restricted to busiimu_test")
    seed_module_witness()
    container = os.environ.get("PG_CONTAINER")
    pg_bin = Path(
        shutil.which("pg_dump") or "/opt/homebrew/opt/postgresql@18/bin/pg_dump"
    ).parent
    prefix = ["docker", "exec", container] if container else []

    def command(name, *args, capture=False):
        executable = name if container else str(pg_bin / name)
        return subprocess.run(
            [*prefix, executable, "-U", "busiimu_migrator", *args],
            check=True,
            text=True,
            capture_output=capture,
        )

    query = "SELECT (SELECT count(*) FROM platform.foundation), (SELECT count(*) FROM identity.users), (SELECT count(*) FROM tenancy.organizations), (SELECT count(*) FROM tenancy.memberships), (SELECT count(*) FROM audit.events), (SELECT count(*) FROM module_engine.installations), (SELECT count(*) FROM module_engine.operations), (SELECT count(*) FROM module_engine.operation_items), (SELECT count(*) FROM module_engine.applied_steps), (SELECT count(*) FROM workspace_notes.workspaces), (SELECT count(*) FROM workspace_notes.notes), (SELECT count(*) FROM module_engine.dependency_locks), (SELECT count(*) FROM workspace_notes.notes WHERE category IS NOT NULL), (SELECT count(*) FROM module_engine.applied_steps WHERE step_id='workspace_notes.upgrade.v2'), (SELECT md5(COALESCE(jsonb_agg(jsonb_build_object('id',id,'tenant',tenant_id,'workspace',workspace_id,'title',title,'body',body,'category',category) ORDER BY id)::text,'[]')) FROM workspace_notes.notes)"
    query += """,
        (SELECT count(*) FROM contacts.parties),
        (SELECT count(*) FROM contacts.addresses),
        (SELECT count(*) FROM contacts.command_receipts),
        (SELECT md5(jsonb_agg(to_jsonb(p) ORDER BY id)::text) FROM contacts.parties p),
        (SELECT md5(jsonb_agg(to_jsonb(a) ORDER BY id)::text) FROM contacts.addresses a),
        (SELECT md5(jsonb_agg(to_jsonb(r) ORDER BY tenant_id,actor_id,operation,key)::text)
         FROM contacts.command_receipts r)
    """
    business_tables = (
        "organization.companies", "organization.branches", "reference_data.units",
        "reference_data.currencies", "reference_data.tax_references", "catalogue.products",
        "catalogue.variants", "crm.leads", "crm.opportunities", "sales.quotations",
        "sales.quotation_lines", "sales.orders", "inventory.warehouses", "inventory.positions",
        "inventory.movements", "inventory.reservations", "inventory.reservation_lines",
        "accounting.accounts", "accounting.invoices", "accounting.payments", "accounting.journals",
        "events.outbox", "events.commercial_activity", "integrations.odoo_partner_imports",
        "knowledge.documents", "purchase.orders", "purchase.order_lines", "purchase.receipts",
    )
    for table in business_tables:
        query += f", (SELECT md5(jsonb_agg(to_jsonb(r) ORDER BY id)::text) FROM {table} r)"
    query += """, (SELECT md5(jsonb_agg(to_jsonb(m) ORDER BY tenant_id,source,external_id)::text)
                 FROM integrations.odoo_partner_map m)"""
    query += """, (SELECT md5(jsonb_agg(to_jsonb(c) ORDER BY tenant_id,document_id,ordinal)::text)
                 FROM knowledge.chunks c)"""
    query += """, (SELECT md5(jsonb_agg(to_jsonb(r) ORDER BY tenant_id,order_id,receipt_id,order_line_id)::text)
                 FROM purchase.receipt_lines r)"""
    with tempfile.TemporaryDirectory(prefix="busiimu-restore-") as directory:
        dump = (
            "/tmp/busiimu-test-backup.dump"
            if container
            else str(Path(directory) / "backup.dump")
        )
        if not container:
            Path(dump).touch(mode=0o600)
        command("pg_dump", "--format=custom", "--file", dump, "busiimu_test")
        command("createdb", "busiimu_restored")
        try:
            command(
                "pg_restore", "--exit-on-error", "--dbname", "busiimu_restored", dump
            )
            before = command(
                "psql", "--dbname", "busiimu_test", "-Atc", query, capture=True
            ).stdout
            after = command(
                "psql", "--dbname", "busiimu_restored", "-Atc", query, capture=True
            ).stdout
            assert all(int(value) > 0 for value in before.strip().split("|")[:11]), (
                "Backup witness is missing"
            )
            assert all(int(value) > 0 for value in before.strip().split("|")[12:14]), (
                "V2 backup witnesses are missing"
            )
            assert all(int(value) > 0 for value in before.strip().split("|")[15:18]), (
                "Contacts backup witnesses are missing"
            )
            business_hashes = before.strip().split("|")[-(len(business_tables) + 3):]
            assert all(len(value) == 32 for value in business_hashes), (
                "Business foundation backup witnesses are missing"
            )
            assert before == after, "Restored domain/audit row counts differ"
            checks = "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname IN ('tenancy','module_engine','workspace_notes','contacts','organization','reference_data','catalogue','crm','sales','inventory','accounting','events','integrations','knowledge','purchase') AND c.relkind='r' AND c.relrowsecurity AND c.relforcerowsecurity"
            assert (
                command(
                    "psql", "--dbname", "busiimu_restored", "-Atc", checks, capture=True
                ).stdout.strip()
                == "46"
            )
            print(
                "PASS: disposable backup restored foundation, domain data, document index and all 46 tenant FORCE RLS tables."
            )
        finally:
            command("dropdb", "busiimu_restored")
            if container:
                subprocess.run(
                    ["docker", "exec", container, "rm", "-f", dump], check=True
                )


if __name__ == "__main__":
    main()
