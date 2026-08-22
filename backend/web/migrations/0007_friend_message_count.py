from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('web', '0006_alter_userprofile_create_time_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='friend',
            name='message_count',
            field=models.IntegerField(default=0),
        ),
    ]
