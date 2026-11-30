# VINC-MULTI-001: rollout sobre la demo existente

Este procedimiento sustituye la sección de seed para base vacía de
`docs/DEPLOYMENT.md` en este rollout. No crea ramas ni bases Neon. El destino
propuesto según la documentación versionada es proyecto `vinculo-preview`
(`green-credit-84686249`), rama `production` (`br-young-sea-begys0tt`),
base `vinculo_demo`, rol `vinculo_demo_owner` y endpoint directo
`ep-billowing-sound-becjeed5.c-9.us-east-2.aws.neon.tech`. El operador debe
confirmar estos datos en Neon antes de cualquier escritura; pueden haber cambiado.

## Puertas previas obligatorias

1. Confirmar en Neon Console proyecto, rama, base, rol y host actuales. Confirmar
   por consulta de solo lectura `current_database()`, `current_user`, revisión
   `0001_vinculo_baseline` y conteos de usuarios, comercios, miembros, compras,
   visitas, movimientos y canjes. Revisar privadamente que todos los datos son
   ficticios. No publicar datos personales ni hashes en el informe.
2. Registrar una huella reproducible de las filas existentes. Coordinar una
   ventana sin usuarios ni operaciones de escritura mientras se toma el
   respaldo, se migra y se actualiza el código; mantener Vercel Authentication.
   No cambiar la variable `DATABASE_URL` compartida ni abrir el acceso público.
3. Crear con `pg_dump -Fc` un respaldo completo de **esa base**, en un archivo
   privado cifrado y fuera del repositorio. No pasar la contraseña como argumento.
   Verificar el código de salida, `pg_restore --list` y el SHA-256 del archivo;
   registrar la ubicación privada y la fecha. Confirmar que puede restaurarse
   antes de proceder. No sobrescribir ni restaurar la base existente como prueba.
   En PowerShell 5.1, con `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`,
   `PGSSLMODE` y `PGPASSWORD` definidos privadamente para el destino confirmado,
   usar `pg_dump -Fc -f <ruta-privada-cifrada>`, comprobar `$LASTEXITCODE`,
   `pg_restore --list <ruta-privada-cifrada> > $null` y volver a comprobar
   `$LASTEXITCODE`; registrar `Get-FileHash <ruta-privada-cifrada> -Algorithm SHA256`.
   Retirar `PGPASSWORD` y las demás variables al terminar. Si `pg_dump` no está
   disponible en la estación autorizada, instalar allí solo el cliente oficial
   PostgreSQL o detener el rollout; no improvisar una exportación parcial.
4. Confirmar que los PR #8, #7 y #6 apuntan a los HEAD revisados, están libres
   de conflictos y tienen CI aprobado. Un merge de la cadena puede activar
   Previews y, al final, Production: verificar esta conducta en Vercel antes de
   fusionar. El código 0002 y la base 0001 no deben atender tráfico juntos.

## Ventana coordinada

1. Mantener la demo sin escrituras. En la sesión privada del operador, obtener
   la URL directa con TLS sin mostrarla y asignarla temporalmente a
   `DATABASE_URL`. Confirmar manualmente Project ID, Branch ID y host en Neon
   Console; validar estructuralmente host, base, rol y TLS antes de Alembic.
   No utilizar la URL del pooler para Alembic.
2. Desde `apps/api`, ejecutar `uv run --locked alembic -c alembic.ini current`.
   Exigir `0001_vinculo_baseline`. Ejecutar una sola vez
   `uv run --locked alembic -c alembic.ini upgrade head` y confirmar
   `0002_merchants_and_program_scope` con `current`. No ejecutar downgrade.
   Si falla, detenerse y conservar el estado para diagnóstico.
3. Comparar los conteos y la huella de registros heredados. La migración 0002
   agrega comercio y sucursal al programa existente, asigna el propietario y
   cajeros existentes y contextualiza registros previos; no debe borrar datos.
4. Ejecutar `python -m app.scripts.seed_multi_staging` **solo** después de
   confirmar el respaldo, la revisión 0002 y el destino. Requiere en el entorno
   temporal `VINCULO_ALLOW_MULTI_EXISTING_SEED=vinc-multi-001`,
   `VINCULO_MULTI_EXPECTED_PROJECT_ID`, `VINCULO_MULTI_EXPECTED_BRANCH_ID`,
   `VINCULO_MULTI_EXPECTED_HOST`, `VINCULO_MULTI_MANUAL_CONFIRMATION` y
   `VINCULO_MULTI_SEED_DATABASE_URL`. El operador introduce los tres
   identificadores observados en Neon Console antes de migrar; el script exige
   su coincidencia exacta, valida la URL y solicita seis contraseñas nuevas
   por prompt privado. No reutilizar contraseñas anteriores. Custodiar las
   nuevas en un gestor privado.
5. Confirmar cuatro comercios en total (el original más Café Aurora, Mercado
   Central y Distrito Barber), seis cuentas nuevas, una cuenta cliente global,
   programas de 5/10/6 sellos y avances de 2/6/5. Verificar que la huella
   heredada sigue igual. Si el seed detecta estado parcial, detenerse.
6. Fusionar la cadena en orden #8 → #7 → #6, conservando sus dependencias y
   comprobando CI antes de cada integración. El último merge a `main` activa
   el código actualizado; comprobar el despliegue y que Vercel Authentication
   permanece activa. Mantener la configuración existente de Vercel. Si
   Production no tiene `DATABASE_URL`, no considerarla una demo funcional:
   utilizar únicamente el Preview protegido que ya apunta al destino aprobado.
7. Validar en el despliegue protegido salud, login, descubrimiento de cuatro
   comercios, tres cartillas nuevas, dashboard de cada propietario y contexto de
   cada cajero. No generar compras ni canjes de evaluación en esta verificación.
   Retirar las variables temporales de la sesión.

Si cualquier puerta falla, no avanzar. No restaurar ni reejecutar migración o
seed automáticamente. Un rollback de código puede ser incompatible con 0002;
mantener la demo cerrada a escrituras y recuperar solo mediante un plan aprobado
que parta del respaldo verificado.
