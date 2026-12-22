from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('ledger', '0001_initial'),
        ('wallets', '0001_initial'),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='ledgerentry',
            options={'ordering': ['-created_at', '-sequence']},
        ),
        migrations.AddField(
            model_name='ledgerentry',
            name='sequence',
            field=models.BigIntegerField(default=0),
        ),
        migrations.AddConstraint(
            model_name='ledgerentry',
            constraint=models.UniqueConstraint(condition=models.Q(('sequence__gt', 0)), fields=('wallet', 'sequence'), name='ledger_unique_sequence_per_wallet'),
        ),
    ]
