-- Read-only MISA inspection. Select the authorized database in SSMS before running.
IF DB_NAME() NOT IN (
    N'MISA',
    N'misa_phase1_test_sqlserver',
    N'misa_phase1_adoption_test_sqlserver',
    N'misa_phase1_incompatible_test_sqlserver'
)
    THROW 50001, 'Select the authorized MISA or disposable MISA test database.', 1;

SELECT DB_NAME() AS database_name,
       SERVERPROPERTY('InstanceName') AS instance_name,
       SERVERPROPERTY('ProductVersion') AS product_version,
       SERVERPROPERTY('Edition') AS edition,
       DATABASEPROPERTYEX(DB_NAME(), 'Collation') AS collation_name;

IF OBJECT_ID(N'dbo.misa_alembic_version', N'U') IS NOT NULL
    EXEC sys.sp_executesql N'SELECT version_num FROM dbo.misa_alembic_version;';

-- Review nullable unfiltered keys. Composite uniqueness applies to the whole key.
SELECT SCHEMA_NAME(t.schema_id) AS schema_name, t.name AS table_name,
       i.name AS index_name, c.name AS nullable_key_column
FROM sys.tables AS t
JOIN sys.indexes AS i ON i.object_id = t.object_id
JOIN sys.index_columns AS ic ON ic.object_id = i.object_id AND ic.index_id = i.index_id
JOIN sys.columns AS c ON c.object_id = t.object_id AND c.column_id = ic.column_id
WHERE t.name LIKE N'misa[_]%' AND i.is_unique = 1 AND i.has_filter = 0
  AND ic.key_ordinal > 0 AND c.is_nullable = 1
ORDER BY t.name, i.name, ic.key_ordinal;

-- Show declared referential actions for review against the application deletion paths.
SELECT OBJECT_SCHEMA_NAME(fk.parent_object_id) AS schema_name,
       OBJECT_NAME(fk.parent_object_id) AS child_table,
       OBJECT_NAME(fk.referenced_object_id) AS referenced_table,
       fk.name AS constraint_name,
       fk.delete_referential_action_desc AS on_delete,
       fk.update_referential_action_desc AS on_update
FROM sys.foreign_keys AS fk
WHERE OBJECT_NAME(fk.parent_object_id) LIKE N'misa[_]%'
ORDER BY child_table, constraint_name;

-- Review Unicode requirements and older SQL Server column types.
SELECT SCHEMA_NAME(t.schema_id) AS schema_name, t.name AS table_name,
       c.name AS column_name, TYPE_NAME(c.system_type_id) AS data_type, c.max_length
FROM sys.tables AS t
JOIN sys.columns AS c ON c.object_id = t.object_id
WHERE t.name LIKE N'misa[_]%' AND TYPE_NAME(c.system_type_id) IN (
    N'text', N'ntext', N'image', N'datetime', N'smalldatetime', N'varchar', N'char'
)
ORDER BY t.name, c.column_id;

-- Declared clustered and nonclustered key widths, excluding included columns.
SELECT SCHEMA_NAME(t.schema_id) AS schema_name, t.name AS table_name,
       i.name AS index_name, i.type_desc, SUM(CONVERT(int, c.max_length)) AS maximum_key_bytes
FROM sys.tables AS t
JOIN sys.indexes AS i ON i.object_id = t.object_id
JOIN sys.index_columns AS ic ON ic.object_id = i.object_id AND ic.index_id = i.index_id
JOIN sys.columns AS c ON c.object_id = t.object_id AND c.column_id = ic.column_id
WHERE t.name LIKE N'misa[_]%' AND i.type IN (1, 2) AND ic.key_ordinal > 0
GROUP BY t.schema_id, t.name, i.name, i.type, i.type_desc
HAVING SUM(CONVERT(int, c.max_length)) > CASE WHEN i.type = 1 THEN 900 ELSE 1700 END;

SELECT SCHEMA_NAME(t.schema_id) AS schema_name, t.name AS table_name, SUM(p.rows) AS estimated_rows
FROM sys.tables AS t
JOIN sys.partitions AS p ON p.object_id = t.object_id AND p.index_id IN (0, 1)
WHERE t.name LIKE N'misa[_]%'
GROUP BY t.schema_id, t.name
ORDER BY t.name;

SELECT SCHEMA_NAME(schema_id) AS schema_name, name AS unrelated_table
FROM sys.tables
WHERE name NOT LIKE N'misa[_]%'
ORDER BY schema_name, unrelated_table;
