from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
    ]

    operations = [
        migrations.CreateModel(
            name='DataPlan',
            fields=[
                ('id', models.CharField(editable=False, max_length=50, primary_key=True, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now_add=True)),
                ('network', models.CharField(choices=[('mtn', 'MTN'), ('airtel', 'Airtel'), ('glo', 'Glo'), ('9mobile', '9mobile')], max_length=10)),
                ('name', models.CharField(max_length=100)),
                ('price', models.BigIntegerField()),
                ('provider_code', models.CharField(max_length=50)),
                ('is_active', models.BooleanField(default=True)),
            ],
            options={
                'ordering': ['network', 'price'],
                'constraints': [models.CheckConstraint(condition=models.Q(('price__gt', 0)), name='dataplan_price_positive'), models.UniqueConstraint(fields=('network', 'provider_code'), name='dataplan_unique_code_per_network')],
            },
        ),
    ]
