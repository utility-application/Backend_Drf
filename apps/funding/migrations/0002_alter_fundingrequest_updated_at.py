from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('funding', '0001_initial'),
    ]

    operations = [
        migrations.AlterField(
            model_name='fundingrequest',
            name='updated_at',
            field=models.DateTimeField(auto_now=True),
        ),
    ]
