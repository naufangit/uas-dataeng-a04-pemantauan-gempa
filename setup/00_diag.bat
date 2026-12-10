@echo off
setlocal
cd /d "%~dp0"
if not exist logs mkdir logs
set "LOG=%~dp0logs\00_diag.txt"
> "%LOG%" echo === DIAG %date% %time%
>>"%LOG%" echo --- user: %USERNAME%  profile: %USERPROFILE%
>>"%LOG%" echo --- PATH: %PATH%
>>"%LOG%" echo --- python
where python >>"%LOG%" 2>&1
where py >>"%LOG%" 2>&1
python --version >>"%LOG%" 2>&1
py -0p >>"%LOG%" 2>&1
python -c "import psycopg2,sys;print('psycopg2',psycopg2.__version__)" >>"%LOG%" 2>&1
python -c "import folium;print('folium',folium.__version__)" >>"%LOG%" 2>&1
python -c "import truststore;print('truststore ok')" >>"%LOG%" 2>&1
>>"%LOG%" echo --- java
where java >>"%LOG%" 2>&1
java -version >>"%LOG%" 2>&1
>>"%LOG%" echo JAVA_HOME=%JAVA_HOME%  HOP_JAVA_HOME=%HOP_JAVA_HOME%
>>"%LOG%" echo --- postgres
where psql >>"%LOG%" 2>&1
dir /b "C:\Program Files\PostgreSQL" >>"%LOG%" 2>&1
dir /s /b "C:\Program Files\PostgreSQL\*\bin\psql.exe" >>"%LOG%" 2>&1
dir /s /b "C:\Program Files\PostgreSQL\*\share\extension\postgis.control" >>"%LOG%" 2>&1
sc query state= all | findstr /i "postgres" >>"%LOG%" 2>&1
netstat -ano | findstr ":5432 " >>"%LOG%" 2>&1
>>"%LOG%" echo --- dbeaver
dir /b "C:\Program Files\DBeaver" >>"%LOG%" 2>&1
dir /b "%LOCALAPPDATA%\DBeaver" >>"%LOG%" 2>&1
dir /b "%APPDATA%\DBeaverData\workspace6\General\.dbeaver" >>"%LOG%" 2>&1
>>"%LOG%" echo --- disk
wmic logicaldisk get caption,freespace,size >>"%LOG%" 2>&1
>>"%LOG%" echo === SELESAI
