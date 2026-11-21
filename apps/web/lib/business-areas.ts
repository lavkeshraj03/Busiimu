type Field = [
  key: string,
  title: string,
  format?: "date" | "reference" | "yes-no" | "state",
];
export type Collection = { path: string; title: string; fields: Field[] };

export const businessAreas = {
  contacts: {
    name: "Contacts",
    icon: "◉",
    summary: "Customers, suppliers, and other parties.",
    permission: "contacts.read",
    collections: [
      {
        path: "parties",
        title: "Directory",
        fields: [
          ["display_name", "Name"],
          ["kind", "Type", "state"],
          ["is_customer", "Customer", "yes-no"],
          ["is_supplier", "Supplier", "yes-no"],
          ["email", "Email"],
        ],
      },
    ],
  },
  crm: {
    name: "CRM",
    icon: "◎",
    summary: "Leads and opportunities by stage.",
    permission: "crm.read",
    collections: [
      {
        path: "leads",
        title: "Leads",
        fields: [
          ["display_name", "Lead"],
          ["qualified", "Qualified", "yes-no"],
          ["created_at", "Created", "date"],
        ],
      },
      {
        path: "opportunities",
        title: "Opportunities",
        fields: [
          ["display_name", "Opportunity"],
          ["won", "Won", "yes-no"],
          ["created_at", "Created", "date"],
        ],
      },
    ],
  },
  sales: {
    name: "Sales",
    icon: "↗",
    summary: "Quotations and confirmed orders.",
    permission: "sales.read",
    collections: [
      {
        path: "quotations",
        title: "Quotations",
        fields: [
          ["id", "Reference", "reference"],
          ["customer_name", "Customer"],
          ["amount", "Amount"],
          ["currency_code", "Currency"],
          ["created_at", "Created", "date"],
        ],
      },
      {
        path: "sales-orders",
        title: "Orders",
        fields: [
          ["id", "Reference", "reference"],
          ["state", "Status", "state"],
          ["quotation_id", "Quotation", "reference"],
          ["created_at", "Created", "date"],
        ],
      },
    ],
  },
  inventory: {
    name: "Inventory",
    icon: "▦",
    summary: "Warehouses and stock movements.",
    permission: "inventory.read",
    collections: [
      {
        path: "warehouses",
        title: "Warehouses",
        fields: [
          ["display_name", "Name"],
          ["code", "Code"],
          ["active", "Active", "yes-no"],
        ],
      },
      {
        path: "stock-movements",
        title: "Stock movements",
        fields: [
          ["id", "Reference", "reference"],
          ["kind", "Type", "state"],
          ["quantity", "Quantity"],
          ["created_at", "Recorded", "date"],
        ],
      },
    ],
  },
  accounting: {
    name: "Accounting",
    icon: "≋",
    summary: "Invoices and posting accounts.",
    permission: "accounting.read",
    collections: [
      {
        path: "invoices",
        title: "Invoices",
        fields: [
          ["id", "Reference", "reference"],
          ["customer_name", "Customer"],
          ["amount", "Amount"],
          ["currency_code", "Currency"],
          ["created_at", "Posted", "date"],
        ],
      },
      {
        path: "accounts",
        title: "Accounts",
        fields: [
          ["display_name", "Account"],
          ["code", "Code"],
          ["role", "Role", "state"],
          ["active", "Active", "yes-no"],
        ],
      },
    ],
  },
} satisfies Record<
  string,
  {
    name: string;
    icon: string;
    summary: string;
    permission: string;
    collections: Collection[];
  }
>;

export type BusinessArea = keyof typeof businessAreas;
