# Busiimu backend development with Odoo 19 as reference

The ERP backend comes first. This working plan maps Odoo Community 19 add-ons to
Busiimu's existing domain boundaries. It keeps PostgreSQL tenant isolation,
permission checks, transaction ownership, and auditable domain commands in the
existing Platform API. Odoo runs as a separate system in Connected Mode.

## What the Odoo source shows

- Odoo separates the supplier order states and approval rules from the stock
  integration. Its `purchase_stock` extension creates incoming stock operations
  on approval and calculates received quantities from completed stock moves.
  [Purchase order model](https://github.com/odoo/odoo/blob/19.0/addons/purchase/models/purchase_order.py),
  [warehouse integration](https://github.com/odoo/odoo/blob/19.0/addons/purchase_stock/models/purchase_order.py),
  [received quantity computation](https://github.com/odoo/odoo/blob/19.0/addons/purchase_stock/models/purchase_order_line.py).
- Sales uses a similar extension boundary. Confirmation in `sale_stock` launches
  the stock rules for the order lines. Busiimu already has an explicit
  confirmation, reservation, and shipment workflow through the Sales and
  Inventory domains. [Odoo sales-to-stock model](https://github.com/odoo/odoo/blob/19.0/addons/sale_stock/models/sale_order.py).
- The Purchase and Purchase Stock manifests distinguish purchasing, receipt
  operations, and accounting dependencies. In Busiimu, Purchase owns RFQ terms,
  ordered quantities and receipt lineage, Inventory owns committed movements and
  balances, and Accounting owns future vendor bills and payable postings.
  [Purchase manifest](https://github.com/odoo/odoo/blob/19.0/addons/purchase/__manifest__.py),
  [Purchase Stock manifest](https://github.com/odoo/odoo/blob/19.0/addons/purchase_stock/__manifest__.py).

## Workflow sequence

| Workflow | Busiimu coverage and remaining work |
|---|---|
| Quote to cash | Existing lead, opportunity, quotation, order confirmation, reservation, shipment, invoice and manual payment. Returns, credits, taxation, and wider fulfillment rules remain. |
| Request to receive | Create a supplier RFQ, confirm it, post partial or full receipts, and reconcile them to stock movements. Each line retains its commercial snapshot. See the [Purchase API](../contracts/CONVENTIONS.md#purchase-orders-and-warehouse-receipts). RFQ revisions, approval thresholds, purchase returns, and cancellation of an unreceived remainder remain. |
| Procure to pay | Post vendor bills against received quantities, record payables, and reconcile vendor payments. Requires accounting decisions about posting, receipt matching, and valuation. |
| Warehouse operations | Build location-level transfers, counts, adjustments, returns, and replenishment on the Inventory ledger. |
| Manufacturing | Bills of materials and production orders depend on Product Catalogue and Inventory, including consumption and finished stock movements. [Odoo Manufacturing](https://github.com/odoo/odoo/blob/19.0/addons/mrp/__manifest__.py). |
| Projects and HR | Establish project and task lifecycles, then connect assignments and time. Keep employee records under HR-specific access. [Odoo Projects](https://github.com/odoo/odoo/blob/19.0/addons/project/__manifest__.py), [Odoo Employees](https://github.com/odoo/odoo/blob/19.0/addons/hr/__manifest__.py). |
| POS and Commerce | Build checkout and order capture on shared product, inventory and accounting capabilities. [Odoo POS](https://github.com/odoo/odoo/blob/19.0/addons/point_of_sale/__manifest__.py), [Odoo eCommerce](https://github.com/odoo/odoo/blob/19.0/addons/website_sale/__manifest__.py). |
