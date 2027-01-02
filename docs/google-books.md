# Covers and metadata from Google Books

If Google Books never finds anything, the cause is usually the missing key. Requests without one
share a single daily quota with every other server that has none, and it is normally spent: Google
answers `429 Quota exceeded` whatever you search for. A key of your own is free and has its own daily
quota.

1. In the Google Cloud console, pick or create a project and
   [enable the Books API](https://console.cloud.google.com/apis/library/books.googleapis.com).
2. Under **APIs & Services > Credentials**, choose **Create credentials > API key**. Restrict the key
   to the Books API, so a leaked key is good for nothing else.
3. Give it to Calibre-Web NG in one of these ways. The first one set wins:

| where | how | takes effect |
|---|---|---|
| Admin page | **Admin > Edit Basic Configuration > Feature Configuration > Google Books API Key** | on save |
| Environment | `GOOGLE_BOOKS_API_KEY=your-key` | on restart |
| File | `GOOGLE_BOOKS_API_KEY_FILE=/path/to/file`, the file holding only the key | at the next search |

The admin page stores the key in `app.db`, and therefore in its backups. The other two keep it out of
the database. With systemd, put the variable in a file only root can read and add this to the service:

```ini
[Service]
EnvironmentFile=/etc/calibre-web-ng.env
```

The file variant suits Docker and systemd secrets. The key is sent in a request header, so it does not
appear in the log when a search fails. If Google Books is still listed under "Not searched" once a key
is set, the log has Google's answer: `403` usually means the Books API is not enabled in that project
or the key is restricted to another API, and `429` means the day's quota is used up.
