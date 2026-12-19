from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('detection', '0004_otprecord_email_otprecord_purpose_and_more'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='userprofile',
            name='cnic',
        ),
        migrations.AlterField(
            model_name='otprecord',
            name='purpose',
            field=models.CharField(
                choices=[
                    ('SIGNUP', 'Signup'),
                    ('RESET', 'Password Reset'),
                    ('DELETE', 'Account Deletion'),
                ],
                default='SIGNUP',
                max_length=10,
            ),
        ),
        migrations.AddField(
            model_name='otprecord',
            name='failed_attempts',
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.CreateModel(
            name='FuelPrice',
            fields=[
                ('id', models.BigAutoField(
                    auto_created=True,
                    primary_key=True,
                    serialize=False,
                    verbose_name='ID',
                )),
                ('fuel_type', models.CharField(
                    choices=[
                        ('PETROL', 'Petrol RON 92'),
                        ('DIESEL', 'High Speed Diesel'),
                        ('KEROSENE', 'Kerosene'),
                    ],
                    max_length=20,
                )),
                ('price_per_liter', models.DecimalField(
                    decimal_places=2,
                    max_digits=8,
                )),
                ('effective_from', models.DateField()),
                ('source_url', models.URLField(blank=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'ordering': ['fuel_type', '-effective_from'],
            },
        ),
        migrations.AddConstraint(
            model_name='fuelprice',
            constraint=models.UniqueConstraint(
                fields=('fuel_type', 'effective_from'),
                name='unique_fuel_price_effective_date',
            ),
        ),
    ]
