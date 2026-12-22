from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
    ]

    operations = [
        migrations.CreateModel(
            name='CablePlan',
            fields=[
                ('id', models.CharField(editable=False, max_length=50, primary_key=True, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now_add=True)),
                ('provider', models.CharField(choices=[('dstv', 'DStv'), ('gotv', 'GOtv'), ('startimes', 'StarTimes')], max_length=20)),
                ('name', models.CharField(max_length=100)),
                ('price', models.BigIntegerField()),
                ('provider_code', models.CharField(max_length=50)),
                ('is_active', models.BooleanField(default=True)),
            ],
            options={
                'ordering': ['provider', 'price'],
                'constraints': [models.CheckConstraint(condition=models.Q(('price__gt', 0)), name='cableplan_price_positive'), models.UniqueConstraint(fields=('provider', 'provider_code'), name='cableplan_unique_code_per_provider')],
            },
        ),
    ]
