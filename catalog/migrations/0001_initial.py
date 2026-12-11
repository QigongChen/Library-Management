from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
    ]

    operations = [
        migrations.CreateModel(
            name='BookCopy',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('copy_code', models.CharField(max_length=64, unique=True)),
                ('title', models.CharField(max_length=200)),
                ('author', models.CharField(max_length=100)),
                ('condition', models.CharField(choices=[('GOOD', '完好'), ('DAMAGED', '破损'), ('LOST', '遗失')], default='GOOD', max_length=7)),
                ('is_effective', models.BooleanField(default=True)),
                ('version', models.PositiveBigIntegerField(default=1)),
            ],
            options={
                'constraints': [models.CheckConstraint(condition=models.Q(('condition__in', ['GOOD', 'DAMAGED', 'LOST'])), name='copy_valid_condition'), models.CheckConstraint(condition=models.Q(('version__gt', 0)), name='copy_positive_version')],
            },
        ),
    ]
