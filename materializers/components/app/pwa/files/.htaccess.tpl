<IfModule mod_rewrite.c>
  RewriteEngine On

  RewriteRule ^api/?$ api/index.php [QSA,L]
  RewriteRule ^api/(.*)$ api/index.php?openm3_route=$1 [QSA,L]

  RewriteCond %{REQUEST_FILENAME} -f [OR]
  RewriteCond %{REQUEST_FILENAME} -d
  RewriteRule ^ - [L]

  RewriteRule ^ index.html [L]
</IfModule>
