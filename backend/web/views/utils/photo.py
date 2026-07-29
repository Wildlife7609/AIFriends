from django.core.files.storage import default_storage

def remove_old_photo(photo):
    if photo and photo.name != "user/photos/default.png":
        if default_storage.exists(photo.name):
            default_storage.delete(photo.name)