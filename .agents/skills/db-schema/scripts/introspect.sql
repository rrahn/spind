-- Emits the public schema as one JSON document for render.py.
-- Run with: psql -XAtq -v ON_ERROR_STOP=1 -f introspect.sql
with tbl as (
    select c.oid, c.relname
    from pg_class c join pg_namespace n on n.oid = c.relnamespace
    where n.nspname = 'public' and c.relkind in ('r', 'p')
),
cols as (
    select a.attrelid, json_agg(json_build_object(
        'name', a.attname,
        'type', format_type(a.atttypid, a.atttypmod),
        'nullable', not a.attnotnull,
        'default', pg_get_expr(d.adbin, d.adrelid)
    ) order by a.attnum) as columns
    from pg_attribute a
    join tbl on tbl.oid = a.attrelid
    left join pg_attrdef d on d.adrelid = a.attrelid and d.adnum = a.attnum
    where a.attnum > 0 and not a.attisdropped
    group by a.attrelid
),
cons as (
    select con.conrelid, json_agg(json_build_object(
        'name', con.conname,
        'kind', con.contype,
        'columns', (
            select json_agg(a.attname order by k.ord)
            from unnest(con.conkey) with ordinality k(attnum, ord)
            join pg_attribute a on a.attrelid = con.conrelid and a.attnum = k.attnum
        ),
        -- Raw relname matches the viewer's table keys; other schemas stay qualified.
        'ref_table', case when con.contype = 'f' then (
            select case when rn.nspname = 'public' then rc.relname else con.confrelid::regclass::text end
            from pg_class rc join pg_namespace rn on rn.oid = rc.relnamespace
            where rc.oid = con.confrelid
        ) end,
        'ref_columns', case when con.contype = 'f' then (
            select json_agg(a.attname order by k.ord)
            from unnest(con.confkey) with ordinality k(attnum, ord)
            join pg_attribute a on a.attrelid = con.confrelid and a.attnum = k.attnum
        ) end,
        'definition', pg_get_constraintdef(con.oid)
    ) order by con.conname) as constraints
    from pg_constraint con join tbl on tbl.oid = con.conrelid
    group by con.conrelid
),
idx as (
    select i.indrelid, json_agg(json_build_object(
        'name', ic.relname,
        'unique', i.indisunique,
        'primary', i.indisprimary,
        -- Key columns only (no INCLUDE); expression keys stay as null placeholders.
        'columns', (
            select json_agg(a.attname order by k.ord)
            from unnest((i.indkey::int2[])[0:i.indnkeyatts - 1]) with ordinality k(attnum, ord)
            left join pg_attribute a on a.attrelid = i.indrelid and a.attnum = k.attnum and k.attnum > 0
        ),
        'predicate', pg_get_expr(i.indpred, i.indrelid),
        'definition', pg_get_indexdef(i.indexrelid)
    ) order by ic.relname) as indexes
    from pg_index i
    join tbl on tbl.oid = i.indrelid
    join pg_class ic on ic.oid = i.indexrelid
    group by i.indrelid
)
select json_build_object(
    'database', current_database(),
    'generated_at', now(),
    'tables', coalesce(json_agg(json_build_object(
        'name', tbl.relname,
        'comment', obj_description(tbl.oid, 'pg_class'),
        'columns', coalesce(cols.columns, '[]'::json),
        'constraints', coalesce(cons.constraints, '[]'::json),
        'indexes', coalesce(idx.indexes, '[]'::json)
    ) order by tbl.relname), '[]'::json)
)
from tbl
left join cols on cols.attrelid = tbl.oid
left join cons on cons.conrelid = tbl.oid
left join idx on idx.indrelid = tbl.oid;
