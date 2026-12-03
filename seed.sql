-- Seed data for two tenants. Cross-tenant isolation is the property under test.

INSERT INTO tenants (id, name) VALUES
    ('t-acme', 'Acme Corp'),
    ('t-globex', 'Globex LLC')
ON CONFLICT (id) DO NOTHING;

INSERT INTO users (id, tenant_id, email, role, status) VALUES
    ('u-acme-admin',  't-acme',   'admin@acme.test',   'admin',  'active'),
    ('u-acme-member', 't-acme',   'member@acme.test',  'member', 'active'),
    ('u-globex-admin','t-globex', 'admin@globex.test', 'admin',  'active'),
    ('u-globex-member','t-globex','member@globex.test','member', 'active')
ON CONFLICT (id) DO NOTHING;

INSERT INTO documents (id, tenant_id, owner_id, title, object_name, scope) VALUES
    ('doc_acme_secret',  't-acme',   'u-acme-admin',   'Acme Q4 plan',     't-acme/doc_acme_secret/original',   'private'),
    ('doc_globex_secret','t-globex', 'u-globex-admin', 'Globex payroll',   't-globex/doc_globex_secret/original','private')
ON CONFLICT (id) DO NOTHING;

INSERT INTO invites (token, tenant_id, role) VALUES
    ('inv-acme-member', 't-acme', 'member')
ON CONFLICT (token) DO NOTHING;
