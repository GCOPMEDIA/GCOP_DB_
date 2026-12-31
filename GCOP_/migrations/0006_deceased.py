from django.db import migrations, models

# These tables were made outside Django, so Django does not add their columns itself.
# member_archive is not used by the app, but it also holds people.
OTHER_TABLES = ("relations", "member_archive")


class Migration(migrations.Migration):

    dependencies = [
        ('GCOP_', '0005_loginattempt'),
    ]

    operations = [
        migrations.AddField(
            model_name='member',
            name='is_deceased',
            field=models.BooleanField(db_default=False, default=False, verbose_name='Deceased'),
        ),
        migrations.AddField(
            model_name='member',
            name='date_of_death',
            field=models.DateField(blank=True, null=True, verbose_name='Date of death'),
        ),
        *(
            migrations.RunSQL(
                f"ALTER TABLE IF EXISTS {table} "
                "ADD COLUMN IF NOT EXISTS is_deceased boolean NOT NULL DEFAULT false, "
                "ADD COLUMN IF NOT EXISTS date_of_death date",
                f"ALTER TABLE IF EXISTS {table} "
                "DROP COLUMN IF EXISTS is_deceased, DROP COLUMN IF EXISTS date_of_death",
            )
            for table in OTHER_TABLES
        ),
    ]
