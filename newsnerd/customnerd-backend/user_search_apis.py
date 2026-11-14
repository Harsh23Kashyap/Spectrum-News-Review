import html
import os
import re
import time
import json
import csv
import unicodedata
import threading
import copy
import hashlib
import logging
from difflib import SequenceMatcher
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone
from urllib.parse import parse_qs, quote_plus, unquote, urlencode, urlparse, urlunparse
from pathlib import Path
from collections import Counter

import requests
from newsapi import NewsApiClient
import openai_translation

EL_PAIS_RSS_URL = "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/portada"
EL_PAIS_RSS_FALLBACK_URL = "https://elpais.com/rss/elpais/portada.xml"
EL_PAIS_AMERICA_RSS_URL = "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/section/america/portada"
EL_PAIS_INTERNACIONAL_RSS_URL = "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/section/internacional/portada"
EL_MUNDO_RSS_URL = "https://e00-elmundo.uecdn.es/elmundo/rss/portada.xml"
LA_VANGUARDIA_RSS_URL = "https://news.google.com/rss/search?q=site:lavanguardia.com&hl=es&gl=ES&ceid=ES:es"
CLARIN_LO_ULTIMO_RSS_URL = "https://www.clarin.com/rss/lo-ultimo/"
CLARIN_POLITICA_RSS_URL = "https://www.clarin.com/rss/politica/"
CLARIN_MUNDO_RSS_URL = "https://www.clarin.com/rss/mundo/"
INFOBAE_RSS_URL = "https://www.infobae.com/arc/outboundfeeds/rss/"
LA_NACION_RSS_URL = "https://www.lanacion.com.ar/arc/outboundfeeds/rss/"
LA_NACION_CL_RSS_URL = "https://news.google.com/rss/search?q=site:lanacion.cl&hl=es-419&gl=CL&ceid=CL:es-419"
EL_ESPANOL_RSS_URL = "https://www.elespanol.com/rss/"
ELDIARIO_ES_RSS_URL = "https://www.eldiario.es/rss/"
REFORMA_RSS_URL = "https://www.reforma.com/rss/portada.xml"
SDPNOTICIAS_RSS_URL = "https://www.sdpnoticias.com/arc/outboundfeeds/rss/?outputType=xml"
EL_UNIVERSAL_RSS_URL = "https://www.eluniversal.com.mx/arc/outboundfeeds/news/?outputType=xml"
LA_TERCERA_RSS_URL = "https://www.latercera.com/arc/outboundfeeds/rss/?outputType=xml"
BIOBIOCHILE_RSS_URL = "https://www.biobiochile.cl/static/feed-rss"
BIOBIOCHILE_NEWS_SITEMAP_URL = "https://www.biobiochile.cl/news-sitemap.xml"
CNN_CHILE_RSS_URL = "https://www.cnnchile.com/_files/sitemaps/sitemap_news.xml"
DIARIO_MX_RSS_URL = "https://diario.mx/rss/feed.xml"
LIBERTAD_DIGITAL_RSS_URL = "http://rss.libertaddigital.com/libertaddigital/portada"
INFOWARS_RSS_URL = "https://www.infowars.com/rss.xml"
ZERO_HEDGE_RSS_URL = "https://feeds.feedburner.com/zerohedge/feed"
L_EQUIPE_RSS_URL = "https://news.google.com/rss/search?q=site:lequipe.fr&hl=fr&gl=FR&ceid=FR:fr"
L_EQUIPE_RSS_FALLBACK_URL = "http://dwh.lequipe.fr/api/edito/rss?path=/"
LE_PARISIEN_RSS_URL = "https://feeds.leparisien.fr/leparisien/rss"
LE_FIGARO_RSS_URL = "https://www.lefigaro.fr/rss/figaro_actualites.xml"
LE_MONDE_RSS_URL = "https://www.lemonde.fr/rss/une.xml"
LIBERATION_RSS_URL = "https://www.liberation.fr/arc/outboundfeeds/rss/"
FRANCE24_FR_RSS_URL = "https://news.google.com/rss/search?q=site:france24.com/fr&hl=fr&gl=FR&ceid=FR:fr"
FRANCE24_FR_RSS_FALLBACK_URL = "https://news.google.com/rss/search?q=site:france24.com/fr&hl=fr&gl=CA&ceid=CA:fr"
FRANCEINFO_RSS_URL = "https://www.francetvinfo.fr/titres.rss"
LA_LIBRE_RSS_URL = "https://www.lalibre.be/rss.xml"
RADIO_CANADA_FR_RSS_URL = "https://ici.radio-canada.ca/rss/4159"
TAGESSCHAU_RSS_URL = "https://www.tagesschau.de/xml/rss2"
ZEIT_ONLINE_RSS_URL = "https://newsfeed.zeit.de/index"
SUEDDEUTSCHE_RSS_URL = "https://rss.sueddeutsche.de/rss/Topthemen"
DER_SPIEGEL_RSS_URL = "https://www.spiegel.de/schlagzeilen/index.rss"
DIE_WELT_RSS_URL = "https://www.welt.de/feeds/latest.rss"
HANDELSBLATT_RSS_URL = "https://www.handelsblatt.com/contentexport/feed/schlagzeilen"
FOCUS_RSS_URL = "https://news.google.com/rss/search?q=site:focus.de&hl=de&gl=DE&ceid=DE:de"
NTV_RSS_URL = "https://www.n-tv.de/rss"
BILD_RSS_URL = "https://www.bild.de/rssfeeds/rss3-20745882,feed=alles.bild.html"
SPORT_DE_RSS_URL = "https://news.google.com/rss/search?q=site:sport.de&hl=de&gl=DE&ceid=DE:de"
NOS_RSS_URL = "https://feeds.nos.nl/nosnieuwsalgemeen"
NRC_RSS_URL = "https://www.nrc.nl/rss/"
TELEGRAAF_RSS_URL = "https://www.telegraaf.nl/rss"
TELEGRAAF_RSS_FALLBACK_URL = "https://news.google.com/rss/search?q=site:telegraaf.nl&hl=nl&gl=NL&ceid=NL:nl"
COMPACT_RSS_URL = "https://www.compact-online.de/feed/"
# Portuguese (High)
GLOBO_RSS_URL = "https://g1.globo.com/rss/g1/"
FOLHA_SP_RSS_URL = "https://feeds.folha.uol.com.br/emcimadahora/rss091.xml"
CNN_BRASIL_RSS_URL = "https://www.cnnbrasil.com.br/feed/"
# Ukrainian (High)
KYIV_POST_RSS_URL = "https://www.kyivpost.com/feed"
BABEL_UA_RSS_URL = "https://babel.ua/rss.xml"
LIGA_NET_RSS_URL = "https://www.liga.net/news/rss.xml"
RBC_UA_RSS_URL = "https://www.rbc.ua/static/rss/all.ukr.rss.xml"
TSN_UA_RSS_URL = "https://tsn.ua/rss/full.rss"
ZN_UA_RSS_URL = "https://news.google.com/rss/search?q=site:zn.ua&hl=uk&gl=UA&ceid=UA:uk"
# Russian (High)
MEDUZA_RSS_URL = "https://meduza.io/rss/all"
MEDIAZONA_RSS_URL = "https://zona.media/rss"
# Romanian (High / Mixed / Unknown)
DIGI24_RSS_URL = "https://news.google.com/rss/search?q=site:digi24.ro&hl=ro&gl=RO&ceid=RO:ro"
HOTNEWS_RO_RSS_URL = "https://news.google.com/rss/search?q=site:hotnews.ro&hl=ro&gl=RO&ceid=RO:ro"
NEWS_RO_RSS_URL = "https://news.google.com/rss/search?q=site:news.ro&hl=ro&gl=RO&ceid=RO:ro"
REALITATEA_RSS_URL = "https://news.google.com/rss/search?q=site:realitatea.net&hl=ro&gl=RO&ceid=RO:ro"
ROMANIA_TV_RSS_URL = "https://news.google.com/rss/search?q=site:romaniatv.net&hl=ro&gl=RO&ceid=RO:ro"
ADEVARUL_RSS_URL = "https://news.google.com/rss/search?q=site:adevarul.ro&hl=ro&gl=RO&ceid=RO:ro"
ANTENA3_RO_RSS_URL = "https://news.google.com/rss/search?q=site:antena3.ro&hl=ro&gl=RO&ceid=RO:ro"
OBSERVATORNEWS_RSS_URL = "https://news.google.com/rss/search?q=site:observatornews.ro&hl=ro&gl=RO&ceid=RO:ro"
STIRILE_PROTV_RSS_URL = "https://news.google.com/rss/search?q=site:stirileprotv.ro&hl=ro&gl=RO&ceid=RO:ro"
MEDIAFAX_RSS_URL = "https://news.google.com/rss/search?q=site:mediafax.ro&hl=ro&gl=RO&ceid=RO:ro"
# Italian (Unknown)
INTERNAZIONALE_RSS_URL = "https://news.google.com/rss/search?q=site:internazionale.it&hl=it&gl=IT&ceid=IT:it"
# Turkish (Mixed)
ANADOLU_AJANSI_RSS_URL = "https://news.google.com/rss/search?q=site:aa.com.tr/tr&hl=tr&gl=TR&ceid=TR:tr"
# English (Very High)
ABC_NEWS_RSS_URL = "https://news.google.com/rss/search?q=site:abcnews.go.com&hl=en-US&gl=US&ceid=US:en"
AP_NEWS_RSS_URL = "https://news.google.com/rss/search?q=site:apnews.com&hl=en-US&gl=US&ceid=US:en"
REUTERS_RSS_URL = "https://news.google.com/rss/search?q=site:reuters.com&hl=en-US&gl=US&ceid=US:en"
RUTLAND_HERALD_RSS_URL = "https://news.google.com/rss/search?q=site:rutlandherald.com&hl=en-US&gl=US&ceid=US:en"
CTV_NEWS_RSS_URL = "https://news.google.com/rss/search?q=site:ctvnews.ca&hl=en-US&gl=US&ceid=US:en"
NPR_RSS_URL = "https://feeds.npr.org/1001/rss.xml"
PBS_NEWSHOUR_RSS_URL = "https://www.pbs.org/newshour/feeds/rss/headlines"
PROPUBLICA_RSS_URL = "https://www.propublica.org/feeds/propublica/main"
# English (High)
WASHINGTON_POST_RSS_URL = "https://news.google.com/rss/search?q=site:washingtonpost.com&hl=en-US&gl=US&ceid=US:en"
HAMILTON_SPEC_RSS_URL = "https://news.google.com/rss/search?q=site:thespec.com&hl=en-US&gl=US&ceid=US:en"
INDEPENDENT_UK_RSS_URL = "https://news.google.com/rss/search?q=site:independent.co.uk&hl=en-US&gl=US&ceid=US:en"
WBAL_TOPSTORIES_RSS_URL = "https://www.wbaltv.com/topstories-rss"
STRAITS_TIMES_OPML_URL = "https://news.google.com/rss/search?q=site:straitstimes.com&hl=en-US&gl=US&ceid=US:en"
# English (Mixed)
THE_STAR_NATION_RSS_URL = "https://www.thestar.com.my/rss/News/Nation"
DAILY_EXPRESS_UK_RSS_URL = "https://news.google.com/rss/search?q=site:express.co.uk&hl=en-US&gl=US&ceid=US:en"
DAILY_MIRROR_UK_RSS_URL = "https://news.google.com/rss/search?q=site:mirror.co.uk&hl=en-US&gl=US&ceid=US:en"
INDIA_TODAY_RSS_URL = "https://news.google.com/rss/search?q=site:indiatoday.in&hl=en-US&gl=US&ceid=US:en"
TIMES_OF_INDIA_RSS_URL = "https://timesofindia.indiatimes.com/rssfeedstopstories.cms"
# English (Unknown)
SPORTSNET_RSS_URL = "https://news.google.com/rss/search?q=site:sportsnet.ca&hl=en-US&gl=US&ceid=US:en"
KULR_TV_RSS_URL = "https://news.google.com/rss/search?q=site:kulr8.com&hl=en-US&gl=US&ceid=US:en"
ECONOMIC_TIMES_RSS_URL = "https://economictimes.indiatimes.com/rssfeedstopstories.cms"
BRISBANE_TIMES_RSS_URL = "https://news.google.com/rss/search?q=site:brisbanetimes.com.au&hl=en-US&gl=US&ceid=US:en"
ENCA_RSS_URL = "https://news.google.com/rss/search?q=site:enca.com&hl=en-US&gl=US&ceid=US:en"
# English additions from dataset IDs 1-50
CITY_NEWS_RSS_URL = "https://news.google.com/rss/search?q=site:citynews.ca&hl=en-US&gl=US&ceid=US:en"
THE_RECORD_RSS_URL = "https://news.google.com/rss/search?q=site:therecord.com&hl=en-US&gl=US&ceid=US:en"
TORONTO_STAR_RSS_URL = "https://news.google.com/rss/search?q=site:thestar.com&hl=en-US&gl=US&ceid=US:en"
EVENING_STANDARD_RSS_URL = "https://news.google.com/rss/search?q=site:standard.co.uk&hl=en-US&gl=US&ceid=US:en"
ROCKY_MOUNTAIN_OUTLOOK_RSS_URL = "https://news.google.com/rss/search?q=site:rockymountainoutlook.com&hl=en-US&gl=US&ceid=US:en"
ROCKY_MOUNTAIN_OUTLOOK_RSS_FALLBACK_URL = "https://news.google.com/rss/search?q=site:rmoutlook.com&hl=en-US&gl=US&ceid=US:en"
ESPN_RSS_URL = "https://news.google.com/rss/search?q=site:espn.com&hl=en-US&gl=US&ceid=US:en"
THE_HINDU_RSS_URL = "https://news.google.com/rss/search?q=site:thehindu.com&hl=en-US&gl=US&ceid=US:en"
BBC_NEWS_RSS_URL = "https://news.google.com/rss/search?q=site:bbc.com/news&hl=en-US&gl=US&ceid=US:en"
CHANNEL_NEWS_ASIA_RSS_URL = "https://www.channelnewsasia.com/rssfeeds/8395986"
CHANNEL_NEWS_ASIA_RSS_FALLBACK_URL = "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml"
CBC_NEWS_RSS_URL = "https://news.google.com/rss/search?q=site:cbc.ca/news&hl=en-US&gl=US&ceid=US:en"
CP24_RSS_URL = "https://news.google.com/rss/search?q=site:cp24.com&hl=en-US&gl=US&ceid=US:en"
GLOBAL_NEWS_RSS_URL = "https://news.google.com/rss/search?q=site:globalnews.ca&hl=en-US&gl=US&ceid=US:en"
MANCHESTER_EVENING_NEWS_RSS_URL = "https://news.google.com/rss/search?q=site:manchestereveningnews.co.uk&hl=en-US&gl=US&ceid=US:en"
CNN_RSS_URL = "https://news.google.com/rss/search?q=site:cnn.com&hl=en-US&gl=US&ceid=US:en"
FOX_NEWS_RSS_URL = "https://news.google.com/rss/search?q=site:foxnews.com&hl=en-US&gl=US&ceid=US:en"
NEW_YORK_POST_RSS_URL = "https://news.google.com/rss/search?q=site:nypost.com&hl=en-US&gl=US&ceid=US:en"
NEWSWEEK_RSS_URL = "https://news.google.com/rss/search?q=site:newsweek.com&hl=en-US&gl=US&ceid=US:en"
KESQ_RSS_URL = "https://news.google.com/rss/search?q=site:kesq.com&hl=en-US&gl=US&ceid=US:en"
KEYT_RSS_URL = "https://news.google.com/rss/search?q=site:keyt.com&hl=en-US&gl=US&ceid=US:en"
KMIZ_RSS_URL = "https://news.google.com/rss/search?q=site:abc17news.com&hl=en-US&gl=US&ceid=US:en"
KVIA_RSS_URL = "https://news.google.com/rss/search?q=site:kvia.com&hl=en-US&gl=US&ceid=US:en"
THE_HILL_RSS_URL = "https://news.google.com/rss/search?q=site:thehill.com&hl=en-US&gl=US&ceid=US:en"
USA_TODAY_RSS_URL = "https://news.google.com/rss/search?q=site:usatoday.com&hl=en-US&gl=US&ceid=US:en"
KRDO_RSS_URL = "https://news.google.com/rss/search?q=site:krdo.com&hl=en-US&gl=US&ceid=US:en"
KIFI_RSS_URL = "https://news.google.com/rss/search?q=site:localnews8.com&hl=en-US&gl=US&ceid=US:en"
WXOW_RSS_URL = "https://news.google.com/rss/search?q=site:wxow.com&hl=en-US&gl=US&ceid=US:en"
NBC_NEWS_RSS_URL = "https://news.google.com/rss/search?q=site:nbcnews.com&hl=en-US&gl=US&ceid=US:en"
SPORTS_ILLUSTRATED_RSS_URL = "https://news.google.com/rss/search?q=site:si.com&hl=en-US&gl=US&ceid=US:en"
INDIA_TV_NEWS_RSS_URL = "https://news.google.com/rss/search?q=site:indiatvnews.com&hl=en-US&gl=US&ceid=US:en"
# English additions from dataset IDs 51-100
NDTV_RSS_URL = "https://news.google.com/rss/search?q=site:ndtv.com&hl=en-US&gl=US&ceid=US:en"
INDIAN_EXPRESS_RSS_URL = "https://news.google.com/rss/search?q=site:indianexpress.com&hl=en-US&gl=US&ceid=US:en"
LIVE_MINT_RSS_URL = "https://news.google.com/rss/search?q=site:livemint.com&hl=en-US&gl=US&ceid=US:en"
FIRSTPOST_NEWS_RSS_URL = "https://news.google.com/rss/search?q=site:firstpost.com&hl=en-US&gl=US&ceid=US:en"
AL_JAZEERA_RSS_URL = "https://news.google.com/rss/search?q=site:aljazeera.com&hl=en-US&gl=US&ceid=US:en"
WALES_ONLINE_RSS_URL = "https://news.google.com/rss/search?q=site:walesonline.co.uk&hl=en-US&gl=US&ceid=US:en"
SKY_NEWS_UK_RSS_URL = "https://news.google.com/rss/search?q=site:news.sky.com&hl=en-US&gl=US&ceid=US:en"
THE_NATIONAL_RSS_URL = "https://news.google.com/rss/search?q=site:thenational.scot&hl=en-US&gl=US&ceid=US:en"
THE_MOSCOW_TIMES_RSS_URL = "https://news.google.com/rss/search?q=site:themoscowtimes.com&hl=en-US&gl=US&ceid=US:en"
HERALD_SUN_RSS_URL = "https://news.google.com/rss/search?q=site:heraldsun.com.au&hl=en-US&gl=US&ceid=US:en"
NEWS_COM_AU_RSS_URL = "https://news.google.com/rss/search?q=site:news.com.au&hl=en-US&gl=US&ceid=US:en"
SYDNEY_MORNING_HERALD_RSS_URL = "https://news.google.com/rss/search?q=site:smh.com.au&hl=en-US&gl=US&ceid=US:en"
THE_AGE_RSS_URL = "https://news.google.com/rss/search?q=site:theage.com.au&hl=en-US&gl=US&ceid=US:en"
THE_WEST_AUSTRALIAN_RSS_URL = "https://news.google.com/rss/search?q=site:thewest.com.au&hl=en-US&gl=US&ceid=US:en"
SEVEN_NEWS_AU_RSS_URL = "https://news.google.com/rss/search?q=site:7news.com.au&hl=en-US&gl=US&ceid=US:en"
WA_TODAY_RSS_URL = "https://news.google.com/rss/search?q=site:watoday.com.au&hl=en-US&gl=US&ceid=US:en"
ABC_AUSTRALIA_RSS_URL = "https://news.google.com/rss/search?q=site:abc.net.au/news&hl=en-US&gl=US&ceid=US:en"
CANBERRA_TIMES_RSS_URL = "https://news.google.com/rss/search?q=site:canberratimes.com.au&hl=en-US&gl=US&ceid=US:en"
BREITBART_RSS_URL = "https://news.google.com/rss/search?q=site:breitbart.com&hl=en-US&gl=US&ceid=US:en"
EPOCH_TIMES_RSS_URL = "https://news.google.com/rss/search?q=site:theepochtimes.com&hl=en-US&gl=US&ceid=US:en"
CNBC_RSS_URL = "https://news.google.com/rss/search?q=site:cnbc.com&hl=en-US&gl=US&ceid=US:en"
RAW_STORY_RSS_URL = "https://news.google.com/rss/search?q=site:rawstory.com&hl=en-US&gl=US&ceid=US:en"
PR_NEWSWIRE_RSS_URL = "https://news.google.com/rss/search?q=site:prnewswire.com&hl=en-US&gl=US&ceid=US:en"
MANILA_TIMES_RSS_URL = "https://news.google.com/rss/search?q=site:manilatimes.net&hl=en-US&gl=US&ceid=US:en"
THE_CITIZEN_RSS_URL = "https://news.google.com/rss/search?q=site:citizen.co.za&hl=en-US&gl=US&ceid=US:en"
ALL_AFRICA_RSS_URL = "https://news.google.com/rss/search?q=site:allafrica.com&hl=en-US&gl=US&ceid=US:en"
IOL_RSS_URL = "https://news.google.com/rss/search?q=site:iol.co.za&hl=en-US&gl=US&ceid=US:en"
NEWS24_RSS_URL = "https://news.google.com/rss/search?q=site:news24.com&hl=en-US&gl=US&ceid=US:en"
CAPITAL_FM_KENYA_RSS_URL = "https://news.google.com/rss/search?q=site:capitalfm.co.ke&hl=en-US&gl=US&ceid=US:en"
DAILY_POST_NIGERIA_RSS_URL = "https://news.google.com/rss/search?q=site:dailypost.ng&hl=en-US&gl=US&ceid=US:en"
SAHARA_REPORTERS_RSS_URL = "https://news.google.com/rss/search?q=site:saharareporters.com&hl=en-US&gl=US&ceid=US:en"
# Spanish additions from dataset IDs 51-100
ABC_ES_RSS_URL = "https://news.google.com/rss/search?q=site:abc.es&hl=es-419&gl=US&ceid=US:es-419"
EL_PERIODICO_RSS_URL = "https://news.google.com/rss/search?q=site:elperiodico.com&hl=es-419&gl=US&ceid=US:es-419"
OKDIARIO_RSS_URL = "https://news.google.com/rss/search?q=site:okdiario.com&hl=es-419&gl=US&ceid=US:es-419"
# English additions from dataset IDs 101-150
CECIL_DAILY_RSS_URL = "https://news.google.com/rss/search?q=site:cecildaily.com&hl=en-US&gl=US&ceid=US:en"
WINNIPEG_FREE_PRESS_RSS_URL = "https://news.google.com/rss/search?q=site:winnipegfreepress.com&hl=en-US&gl=US&ceid=US:en"
MY_MOTHER_LODE_RSS_URL = "https://news.google.com/rss/search?q=site:mymotherlode.com&hl=en-US&gl=US&ceid=US:en"
NEWSDAY_RSS_URL = "https://news.google.com/rss/search?q=site:newsday.com&hl=en-US&gl=US&ceid=US:en"
BECKLEY_REGISTER_HERALD_RSS_URL = "https://news.google.com/rss/search?q=site:register-herald.com&hl=en-US&gl=US&ceid=US:en"
OSKALOOSA_HERALD_RSS_URL = "https://news.google.com/rss/search?q=site:oskaloosaherald.com&hl=en-US&gl=US&ceid=US:en"
YANKTON_PRESS_DAKOTAN_RSS_URL = "https://news.google.com/rss/search?q=site:yankton.net&hl=en-US&gl=US&ceid=US:en"
DEVDISCOURSE_RSS_URL = "https://news.google.com/rss/search?q=site:devdiscourse.com&hl=en-US&gl=US&ceid=US:en"
INDEPENDENT_US_RSS_URL = "https://news.google.com/rss/search?q=site:independent.co.uk&hl=en-US&gl=US&ceid=US:en"
OTTUMWA_COURIER_RSS_URL = "https://news.google.com/rss/search?q=site:ottumwacourier.com&hl=en-US&gl=US&ceid=US:en"
READINGEAGLE_RSS_URL = "https://news.google.com/rss/search?q=site:readingeagle.com&hl=en-US&gl=US&ceid=US:en"
WBOC_16_RSS_URL = "https://news.google.com/rss/search?q=site:wboc.com&hl=en-US&gl=US&ceid=US:en"
BELOIT_DAILY_NEWS_RSS_URL = "https://news.google.com/rss/search?q=site:beloitdailynews.com&hl=en-US&gl=US&ceid=US:en"
IDAHO_PRESS_RSS_URL = "https://news.google.com/rss/search?q=site:idahopress.com&hl=en-US&gl=US&ceid=US:en"
FREE_MALAYSIA_TODAY_RSS_URL = "https://news.google.com/rss/search?q=site:freemalaysiatoday.com&hl=en-US&gl=US&ceid=US:en"
CASTANET_RSS_URL = "https://news.google.com/rss/search?q=site:castanet.net&hl=en-US&gl=US&ceid=US:en"
FLAMBOROUGHTODAY_RSS_URL = "https://news.google.com/rss/search?q=site:flamboroughtoday.com&hl=en-US&gl=US&ceid=US:en"
GB_NEWS_RSS_URL = "https://news.google.com/rss/search?q=site:gbnews.com&hl=en-US&gl=US&ceid=US:en"
NATIONAL_REVIEW_RSS_URL = "https://news.google.com/rss/search?q=site:nationalreview.com&hl=en-US&gl=US&ceid=US:en"
UPSTRACT_RSS_URL = "https://news.google.com/rss/search?q=site:upstract.com&hl=en-US&gl=US&ceid=US:en"
KIONCENTRALCOAST_RSS_URL = "https://news.google.com/rss/search?q=site:kion546.com&hl=en-US&gl=US&ceid=US:en"
KTEN_RSS_URL = "https://news.google.com/rss/search?q=site:kten.com&hl=en-US&gl=US&ceid=US:en"
DEMOCRATICACCENT_RSS_URL = "https://news.google.com/rss/search?q=site:democraticaccent.com&hl=en-US&gl=US&ceid=US:en"
BIZTOC_RSS_URL = "https://news.google.com/rss/search?q=site:biztoc.com&hl=en-US&gl=US&ceid=US:en"
ASHEPOSTANDTIMES_RSS_URL = "https://news.google.com/rss/search?q=site:ashepostandtimes.com&hl=en-US&gl=US&ceid=US:en"
COLUMBIA_GORGE_NEWS_RSS_URL = "https://news.google.com/rss/search?q=site:columbiagorgenews.com&hl=en-US&gl=US&ceid=US:en"
DAILY_POST_ATHENIAN_RSS_URL = "https://news.google.com/rss/search?q=site:dailypostathenian.com&hl=en-US&gl=US&ceid=US:en"
DELAWARE_BUSINESS_NOW_RSS_URL = "https://news.google.com/rss/search?q=site:delawarebusinessnow.com&hl=en-US&gl=US&ceid=US:en"
EL_PASO_INC_RSS_URL = "https://news.google.com/rss/search?q=site:elpasoinc.com&hl=en-US&gl=US&ceid=US:en"
ELKHART_TRUTH_RSS_URL = "https://news.google.com/rss/search?q=site:elkharttruth.com&hl=en-US&gl=US&ceid=US:en"
GUAM_DAILY_POST_RSS_URL = "https://news.google.com/rss/search?q=site:postguam.com&hl=en-US&gl=US&ceid=US:en"
WATAUGA_DEMOCRAT_RSS_URL = "https://news.google.com/rss/search?q=site:wataugademocrat.com&hl=en-US&gl=US&ceid=US:en"
WCSI_1010_RSS_URL = "https://news.google.com/rss/search?q=site:1010wcsi.com&hl=en-US&gl=US&ceid=US:en"
FOX_WILMINGTON_RSS_URL = "https://news.google.com/rss/search?q=site:foxwilmington.com&hl=en-US&gl=US&ceid=US:en"
RUNNERS_WORLD_RSS_URL = "https://news.google.com/rss/search?q=site:runnersworld.com&hl=en-US&gl=US&ceid=US:en"
ATHLETICS_ILLUSTRATED_RSS_URL = "https://news.google.com/rss/search?q=site:athleticsillustrated.com&hl=en-US&gl=US&ceid=US:en"
CANADIAN_RUNNING_MAGAZINE_RSS_URL = "https://news.google.com/rss/search?q=site:runningmagazine.ca&hl=en-US&gl=US&ceid=US:en"
ESSENTIALLY_SPORTS_RSS_URL = "https://news.google.com/rss/search?q=site:essentiallysports.com&hl=en-US&gl=US&ceid=US:en"
TRACK_FIELD_NEWS_RSS_URL = "https://news.google.com/rss/search?q=site:trackandfieldnews.com&hl=en-US&gl=US&ceid=US:en"
ATHLETICS_WEEKLY_RSS_URL = "https://news.google.com/rss/search?q=site:athleticsweekly.com&hl=en-US&gl=US&ceid=US:en"
HEAVY_RSS_URL = "https://news.google.com/rss/search?q=site:heavy.com&hl=en-US&gl=US&ceid=US:en"
SPORTSKEEDA_RSS_URL = "https://news.google.com/rss/search?q=site:sportskeeda.com&hl=en-US&gl=US&ceid=US:en"
TOTAL_PRO_SPORTS_RSS_URL = "https://news.google.com/rss/search?q=site:totalprosports.com&hl=en-US&gl=US&ceid=US:en"
# Spanish additions from dataset IDs 101-150
NOTICIASYA_RSS_URL = "https://news.google.com/rss/search?q=site:noticiasya.com&hl=es-419&gl=US&ceid=US:es-419"
# Additions from dataset IDs 151-200
# German
AACHENER_ZEITUNG_RSS_URL = "https://news.google.com/rss/search?q=site:aachener-zeitung.de&hl=de&gl=DE&ceid=DE:de"
FUSSBALLDATEN_RSS_URL = "https://news.google.com/rss/search?q=site:fussballdaten.de&hl=de&gl=DE&ceid=DE:de"
ONETZ_RSS_URL = "https://news.google.com/rss/search?q=site:onetz.de&hl=de&gl=DE&ceid=DE:de"
SPORTSCHAU_DE_RSS_URL = "https://news.google.com/rss/search?q=site:sportschau.de&hl=de&gl=DE&ceid=DE:de"
TZ_DE_RSS_URL = "https://news.google.com/rss/search?q=site:tz.de&hl=de&gl=DE&ceid=DE:de"
WZ_DE_RSS_URL = "https://news.google.com/rss/search?q=site:wz.de&hl=de&gl=DE&ceid=DE:de"
# English
NEWS9_LIVE_RSS_URL = "https://news.google.com/rss/search?q=site:news9live.com&hl=en-US&gl=US&ceid=US:en"
NEWSDRUM_RSS_URL = "https://news.google.com/rss/search?q=site:newsdrum.in&hl=en-IN&gl=IN&ceid=IN:en"
ASHLEY_NEWS_OBSERVER_RSS_URL = "https://news.google.com/rss/search?q=site:ashleynewsobserver.com&hl=en-US&gl=US&ceid=US:en"
GOSKAGIT_RSS_URL = "https://news.google.com/rss/search?q=site:goskagit.com&hl=en-US&gl=US&ceid=US:en"
RUN_BLOG_RUN_RSS_URL = "https://news.google.com/rss/search?q=site:runblogrun.com&hl=en-US&gl=US&ceid=US:en"
LATESTLY_RSS_URL = "https://news.google.com/rss/search?q=site:latestly.com&hl=en-IN&gl=IN&ceid=IN:en"
THE_SIASAT_DAILY_RSS_URL = "https://news.google.com/rss/search?q=site:siasat.com&hl=en-IN&gl=IN&ceid=IN:en"
MADHYAMAM_ONLINE_RSS_URL = "https://news.google.com/rss/search?q=site:madhyamam.com&hl=en-IN&gl=IN&ceid=IN:en"
PERSPECTIVE_MEDIA_RSS_URL = "https://news.google.com/rss/search?q=site:perspectivemedia.com&hl=en-US&gl=US&ceid=US:en"
# Spanish
EUROPAPRESS_RSS_URL = "https://news.google.com/rss/search?q=site:europapress.es&hl=es-ES&gl=ES&ceid=ES:es"
TWENTY_MINUTOS_RSS_URL = "https://news.google.com/rss/search?q=site:20minutos.es&hl=es-ES&gl=ES&ceid=ES:es"
EL_DEBATE_RSS_URL = "https://news.google.com/rss/search?q=site:eldebate.com&hl=es-ES&gl=ES&ceid=ES:es"
THE_OBJECTIVE_RSS_URL = "https://news.google.com/rss/search?q=site:theobjective.com&hl=es-ES&gl=ES&ceid=ES:es"
EL_CORREO_GALLEGO_RSS_URL = "https://news.google.com/rss/search?q=site:elcorreogallego.es&hl=es-ES&gl=ES&ceid=ES:es"
EL_CORREO_WEB_RSS_URL = "https://news.google.com/rss/search?q=site:elcorreoweb.es&hl=es-ES&gl=ES&ceid=ES:es"
LA_CRONICA_BADAJOZ_RSS_URL = "https://news.google.com/rss/search?q=site:lacronicabadajoz.com&hl=es-ES&gl=ES&ceid=ES:es"
VILAWEB_RSS_URL = "https://news.google.com/rss/search?q=site:vilaweb.cat&hl=ca&gl=ES&ceid=ES:ca"
LA_PROVINCIA_RSS_URL = "https://news.google.com/rss/search?q=site:laprovincia.es&hl=es-ES&gl=ES&ceid=ES:es"
INFORMACION_ES_RSS_URL = "https://news.google.com/rss/search?q=site:informacion.es&hl=es-ES&gl=ES&ceid=ES:es"
# Russian
CURRENTTIME_TV_RSS_URL = "https://news.google.com/rss/search?q=site:currenttime.tv&hl=ru&gl=RU&ceid=RU:ru"
RTVI_RSS_URL = "https://news.google.com/rss/search?q=site:rtvi.com&hl=ru&gl=RU&ceid=RU:ru"
CHARTER97_RSS_URL = "https://news.google.com/rss/search?q=site:charter97.org&hl=ru&gl=RU&ceid=RU:ru"
ISTORIES_MEDIA_RSS_URL = "https://news.google.com/rss/search?q=site:istories.media&hl=ru&gl=RU&ceid=RU:ru"
# Ukrainian
KORRESPONDENT_RSS_URL = "https://news.google.com/rss/search?q=site:korrespondent.net&hl=uk&gl=UA&ceid=UA:uk"
CENSOR_NET_RSS_URL = "https://news.google.com/rss/search?q=site:censor.net&hl=uk&gl=UA&ceid=UA:uk"
UNN_UA_RSS_URL = "https://news.google.com/rss/search?q=site:unn.ua&hl=uk&gl=UA&ceid=UA:uk"
ESPRESO_TV_RSS_URL = "https://news.google.com/rss/search?q=site:espreso.tv&hl=uk&gl=UA&ceid=UA:uk"
GLAVCOM_UA_RSS_URL = "https://news.google.com/rss/search?q=site:glavcom.ua&hl=uk&gl=UA&ceid=UA:uk"
# Additions from dataset IDs 201-265
# English
NINE_NEWS_AU_RSS_URL = "https://news.google.com/rss/search?q=site:9news.com.au&hl=en-AU&gl=AU&ceid=AU:en"
PERTHNOW_RSS_URL = "https://news.google.com/rss/search?q=site:perthnow.com.au&hl=en-AU&gl=AU&ceid=AU:en"
DNYUZ_RSS_URL = "https://news.google.com/rss/search?q=site:dnyuz.com&hl=en-US&gl=US&ceid=US:en"
NEMOS_NEWS_NETWORK_RSS_URL = "https://news.google.com/rss/search?q=site:nemosnewsnetwork.com&hl=en-US&gl=US&ceid=US:en"
BENZINGA_RSS_URL = "https://news.google.com/rss/search?q=site:benzinga.com&hl=en-US&gl=US&ceid=US:en"
ONE_NEWS_PAGE_RSS_URL = "https://news.google.com/rss/search?q=site:onenewspage.com&hl=en-US&gl=US&ceid=US:en"
STOCKTITAN_RSS_URL = "https://news.google.com/rss/search?q=site:stocktitan.net&hl=en-US&gl=US&ceid=US:en"
TS2_TECH_RSS_URL = "https://news.google.com/rss/search?q=site:ts2.tech&hl=en-US&gl=US&ceid=US:en"
POP_NEWS_RSS_URL = "https://news.google.com/rss/search?q=site:popnews.com&hl=en-US&gl=US&ceid=US:en"
THEPRESS_NET_RSS_URL = "https://news.google.com/rss/search?q=site:thepress.net&hl=en-US&gl=US&ceid=US:en"
BRIEFLY_RSS_URL = "https://news.google.com/rss/search?q=site:briefly.co.za&hl=en-ZA&gl=ZA&ceid=ZA:en"
INSIDEPOLITIC_ZA_RSS_URL = "https://news.google.com/rss/search?q=site:insidepolitic.co.za&hl=en-ZA&gl=ZA&ceid=ZA:en"
THE_SOUTH_AFRICAN_RSS_URL = "https://news.google.com/rss/search?q=site:thesouthafrican.com&hl=en-ZA&gl=ZA&ceid=ZA:en"
LEGIT_NG_RSS_URL = "https://news.google.com/rss/search?q=site:legit.ng&hl=en-NG&gl=NG&ceid=NG:en"
MEDIATALKAFRICA_RSS_URL = "https://news.google.com/rss/search?q=site:mediatalkafrica.com&hl=en-NG&gl=NG&ceid=NG:en"
PREMIUM_TIMES_NIGERIA_RSS_URL = "https://news.google.com/rss/search?q=site:premiumtimesng.com&hl=en-NG&gl=NG&ceid=NG:en"
THE_PODIUM_MEDIA_RSS_URL = "https://news.google.com/rss/search?q=site:thepodiummedia.com&hl=en-NG&gl=NG&ceid=NG:en"
THE_WHISTLER_NIGERIA_RSS_URL = "https://news.google.com/rss/search?q=site:thewhistler.ng&hl=en-NG&gl=NG&ceid=NG:en"
SNL24_RSS_URL = "https://news.google.com/rss/search?q=site:snl24.com&hl=en-ZA&gl=ZA&ceid=ZA:en"
SUNDAY_WORLD_RSS_URL = "https://news.google.com/rss/search?q=site:sundayworld.co.za&hl=en-ZA&gl=ZA&ceid=ZA:en"
KAHAWATUNGU_RSS_URL = "https://news.google.com/rss/search?q=site:kahawatungu.com&hl=en-KE&gl=KE&ceid=KE:en"
KENYA_TIMES_RSS_URL = "https://news.google.com/rss/search?q=site:thekenyatimes.com&hl=en-KE&gl=KE&ceid=KE:en"
TUKO_KE_RSS_URL = "https://news.google.com/rss/search?q=site:tuko.co.ke&hl=en-KE&gl=KE&ceid=KE:en"
FLYING_EZE_RSS_URL = "https://news.google.com/rss/search?q=site:flyingeze.com&hl=en-NG&gl=NG&ceid=NG:en"
NATIONAL_ACCORD_NEWSPAPER_RSS_URL = "https://news.google.com/rss/search?q=site:nationalaccordnewspaper.com&hl=en-NG&gl=NG&ceid=NG:en"
NIGERIAN_NEWS_ONLINE_RSS_URL = "https://news.google.com/rss/search?q=site:nigeriannewsdirect.com&hl=en-NG&gl=NG&ceid=NG:en"
THENGBLOG_RSS_URL = "https://news.google.com/rss/search?q=site:thengblog.com.ng&hl=en-NG&gl=NG&ceid=NG:en"
DAILY_TRUST_RSS_URL = "https://news.google.com/rss/search?q=site:dailytrust.com&hl=en-NG&gl=NG&ceid=NG:en"
TVCNEWS_RSS_URL = "https://news.google.com/rss/search?q=site:tvcnews.tv&hl=en-NG&gl=NG&ceid=NG:en"
GISTREEL_RSS_URL = "https://news.google.com/rss/search?q=site:gistreel.com&hl=en-NG&gl=NG&ceid=NG:en"
THE_BULRUSHES_RSS_URL = "https://news.google.com/rss/search?q=site:thebulrushes.com&hl=en-ZA&gl=ZA&ceid=ZA:en"
FLOYD_CHRONICLE_TIMES_RSS_URL = "https://news.google.com/rss/search?q=site:swvatoday.com&hl=en-US&gl=US&ceid=US:en"
INSIDENOVA_RSS_URL = "https://news.google.com/rss/search?q=site:insidenova.com&hl=en-US&gl=US&ceid=US:en"
WEBSTER_COUNTY_CITIZEN_RSS_URL = "https://news.google.com/rss/search?q=site:webstercountycitizen.com&hl=en-US&gl=US&ceid=US:en"
MYKXLG_RSS_URL = "https://news.google.com/rss/search?q=site:mykxlg.com&hl=en-US&gl=US&ceid=US:en"
BUENOS_AIRES_TIMES_RSS_URL = "https://news.google.com/rss/search?q=site:batimes.com.ar&hl=en-US&gl=US&ceid=US:en"
JACOBIN_RSS_URL = "https://news.google.com/rss/search?q=site:jacobin.com&hl=en-US&gl=US&ceid=US:en"
# Portuguese
JOVEM_PAN_NEWS_RSS_URL = "https://news.google.com/rss/search?q=site:jovempan.com.br&hl=pt-BR&gl=BR&ceid=BR:pt-419"
# Spanish
AMBITO_RSS_URL = "https://news.google.com/rss/search?q=site:ambito.com&hl=es-419&gl=AR&ceid=AR:es-419"
ELDIARIOAR_RSS_URL = "https://news.google.com/rss/search?q=site:eldiarioar.com&hl=es-419&gl=AR&ceid=AR:es-419"
FILO_NEWS_RSS_URL = "https://news.google.com/rss/search?q=site:filo.news&hl=es-419&gl=AR&ceid=AR:es-419"
NOTICIAS_ARGENTINAS_RSS_URL = "https://news.google.com/rss/search?q=site:noticiasargentinas.com&hl=es-419&gl=AR&ceid=AR:es-419"
PERFIL_RSS_URL = "https://news.google.com/rss/search?q=site:perfil.com&hl=es-419&gl=AR&ceid=AR:es-419"
EL_CRONISTA_RSS_URL = "https://news.google.com/rss/search?q=site:cronista.com&hl=es-419&gl=AR&ceid=AR:es-419"
POLITICARGENTINA_RSS_URL = "https://news.google.com/rss/search?q=site:politicargentina.com&hl=es-419&gl=AR&ceid=AR:es-419"
BORDER_PERIODISMO_RSS_URL = "https://news.google.com/rss/search?q=site:borderperiodismo.com&hl=es-419&gl=AR&ceid=AR:es-419"
DIARIOPANORAMA_RSS_URL = "https://news.google.com/rss/search?q=site:diariopanorama.com&hl=es-419&gl=AR&ceid=AR:es-419"
ELCANCILLER_RSS_URL = "https://news.google.com/rss/search?q=site:elcanciller.com&hl=es-419&gl=AR&ceid=AR:es-419"
LAGACETA_AR_RSS_URL = "https://news.google.com/rss/search?q=site:lagaceta.com.ar&hl=es-419&gl=AR&ceid=AR:es-419"
DATACLAVE_RSS_URL = "https://news.google.com/rss/search?q=site:dataclave.com.ar&hl=es-419&gl=AR&ceid=AR:es-419"
EL_INTRANSIGENTE_RSS_URL = "https://news.google.com/rss/search?q=site:elintransigente.com&hl=es-419&gl=AR&ceid=AR:es-419"
RIONEGRO_AR_RSS_URL = "https://news.google.com/rss/search?q=site:rionegro.com.ar&hl=es-419&gl=AR&ceid=AR:es-419"
SOMOS_JUJUY_RSS_URL = "https://news.google.com/rss/search?q=site:somosjujuy.com.ar&hl=es-419&gl=AR&ceid=AR:es-419"
REVISTA_PAPARAZZI_RSS_URL = "https://news.google.com/rss/search?q=site:paparazzi.com.ar&hl=es-419&gl=AR&ceid=AR:es-419"
ADNSUR_RSS_URL = "https://news.google.com/rss/search?q=site:adnsur.com.ar&hl=es-419&gl=AR&ceid=AR:es-419"
CAMBIO21_CL_RSS_URL = "https://news.google.com/rss/search?q=site:cambio21.cl&hl=es-419&gl=CL&ceid=CL:es-419"
# Additions from dataset IDs 266-327
# Spanish
PNT_CL_RSS_URL = "https://news.google.com/rss/search?q=site:pnt.cl&hl=es-419&gl=CL&ceid=CL:es-419"
LA_HORA_CL_RSS_URL = "https://news.google.com/rss/search?q=site:lahora.cl&hl=es-419&gl=CL&ceid=CL:es-419"
INFOGATE_CL_RSS_URL = "https://news.google.com/rss/search?q=site:infogate.cl&hl=es-419&gl=CL&ceid=CL:es-419"
REDGOL_CL_RSS_URL = "https://news.google.com/rss/search?q=site:redgol.cl&hl=es-419&gl=CL&ceid=CL:es-419"
DUPLOS_CL_RSS_URL = "https://news.google.com/rss/search?q=site:duplos.cl&hl=es-419&gl=CL&ceid=CL:es-419"
FMDOS_RSS_URL = "https://news.google.com/rss/search?q=site:fmdos.cl&hl=es-419&gl=CL&ceid=CL:es-419"
RADIO_IMAGINA_RSS_URL = "https://news.google.com/rss/search?q=site:radioimagina.cl&hl=es-419&gl=CL&ceid=CL:es-419"
DIARIOESTRATEGIA_CL_RSS_URL = "https://news.google.com/rss/search?q=site:diarioestrategia.cl&hl=es-419&gl=CL&ceid=CL:es-419"
INFOLIBRE_ES_RSS_URL = "https://news.google.com/rss/search?q=site:infolibre.es&hl=es-ES&gl=ES&ceid=ES:es"
DEPOR_RSS_URL = "https://news.google.com/rss/search?q=site:depor.com&hl=es-419&gl=PE&ceid=PE:es-419"
DOBLE_AMARILLA_RSS_URL = "https://news.google.com/rss/search?q=site:dobleamarilla.com.ar&hl=es-419&gl=AR&ceid=AR:es-419"
SPORT_ES_RSS_URL = "https://news.google.com/rss/search?q=site:sport.es&hl=es-ES&gl=ES&ceid=ES:es"
EL_ECONOMISTA_RSS_URL = "https://news.google.com/rss/search?q=site:eleconomista.com.mx&hl=es-419&gl=MX&ceid=MX:es-419"
EL_FINANCIERO_RSS_URL = "https://news.google.com/rss/search?q=site:elfinanciero.com.mx&hl=es-419&gl=MX&ceid=MX:es-419"
EL_DIARIO_DE_CHIHUAHUA_RSS_URL = "https://news.google.com/rss/search?q=site:eldiariodechihuahua.mx&hl=es-419&gl=MX&ceid=MX:es-419"
NMAS_RSS_URL = "https://news.google.com/rss/search?q=site:nmas.com.mx&hl=es-419&gl=MX&ceid=MX:es-419"
TV_AZTECA_RSS_URL = "https://news.google.com/rss/search?q=site:tvazteca.com&hl=es-419&gl=MX&ceid=MX:es-419"
VANGUARDIA_MX_RSS_URL = "https://news.google.com/rss/search?q=site:vanguardia.com.mx&hl=es-419&gl=MX&ceid=MX:es-419"
EL_NORTE_RSS_URL = "https://news.google.com/rss/search?q=site:elnorte.com&hl=es-419&gl=MX&ceid=MX:es-419"
ADN40_RSS_URL = "https://news.google.com/rss/search?q=site:adn40.mx&hl=es-419&gl=MX&ceid=MX:es-419"
AZTECA_PUEBLA_RSS_URL = "https://news.google.com/rss/search?q=site:aztecapuebla.com&hl=es-419&gl=MX&ceid=MX:es-419"
INDEPENDIENTE_ESPANOL_RSS_URL = "https://news.google.com/rss/search?q=site:independentespanol.com&hl=es-419&gl=US&ceid=US:es-419"
PROCESO_DIGITAL_RSS_URL = "https://news.google.com/rss/search?q=site:procesodigital.hn&hl=es-419&gl=HN&ceid=HN:es-419"
# English
WASHINGTON_TOP_NEWS_RSS_URL = "https://news.google.com/rss/search?q=site:wtop.com&hl=en-US&gl=US&ceid=US:en"
BOSTON_HERALD_RSS_URL = "https://news.google.com/rss/search?q=site:bostonherald.com&hl=en-US&gl=US&ceid=US:en"
DAILY_LOCAL_NEWS_RSS_URL = "https://news.google.com/rss/search?q=site:dailylocal.com&hl=en-US&gl=US&ceid=US:en"
STABROEK_NEWS_RSS_URL = "https://news.google.com/rss/search?q=site:stabroeknews.com&hl=en-US&gl=US&ceid=US:en"
DEMERARA_WAVES_RSS_URL = "https://news.google.com/rss/search?q=site:demerarawaves.com&hl=en-US&gl=US&ceid=US:en"
GUYANA_CHRONICLE_RSS_URL = "https://news.google.com/rss/search?q=site:guyanachronicle.com&hl=en-US&gl=US&ceid=US:en"
GUYANA_TIMES_RSS_URL = "https://news.google.com/rss/search?q=site:guyanatimesgy.com&hl=en-US&gl=US&ceid=US:en"
INEWS_GUYANA_RSS_URL = "https://news.google.com/rss/search?q=site:inewsguyana.com&hl=en-US&gl=US&ceid=US:en"
NEWSROOM_GUYANA_RSS_URL = "https://news.google.com/rss/search?q=site:newsroom.gy&hl=en-US&gl=US&ceid=US:en"
NATIONNEWS_RSS_URL = "https://news.google.com/rss/search?q=site:nationnews.com&hl=en-US&gl=US&ceid=US:en"
CARIBBEAN_LATAM_DAILY_RSS_URL = "https://news.google.com/rss/search?q=site:caribbeannewsglobal.com&hl=en-US&gl=US&ceid=US:en"
BARBADOS_TODAY_RSS_URL = "https://news.google.com/rss/search?q=site:barbadostoday.bb&hl=en-US&gl=US&ceid=US:en"
CBC_BARBADOS_RSS_URL = "https://news.google.com/rss/search?q=site:cbc.bb&hl=en-US&gl=US&ceid=US:en"
KPVI_RSS_URL = "https://news.google.com/rss/search?q=site:kpvi.com&hl=en-US&gl=US&ceid=US:en"
# German
LVZ_RSS_URL = "https://news.google.com/rss/search?q=site:lvz.de&hl=de&gl=DE&ceid=DE:de"
SPIEGEL_RSS_URL = "https://news.google.com/rss/search?q=site:spiegel.de&hl=de&gl=DE&ceid=DE:de"
WELT_RSS_URL = "https://news.google.com/rss/search?q=site:welt.de&hl=de&gl=DE&ceid=DE:de"
RND_RSS_URL = "https://news.google.com/rss/search?q=site:rnd.de&hl=de&gl=DE&ceid=DE:de"
T_ONLINE_RSS_URL = "https://news.google.com/rss/search?q=site:t-online.de&hl=de&gl=DE&ceid=DE:de"
DEUTSCHLANDFUNK_RSS_URL = "https://news.google.com/rss/search?q=site:deutschlandfunk.de&hl=de&gl=DE&ceid=DE:de"
BADISCHE_NEUESTE_NACHRICHTEN_RSS_URL = "https://news.google.com/rss/search?q=site:bnn.de&hl=de&gl=DE&ceid=DE:de"
MAINWELLE_RSS_URL = "https://news.google.com/rss/search?q=site:mainwelle.de&hl=de&gl=DE&ceid=DE:de"
NORDBAYERN_RSS_URL = "https://news.google.com/rss/search?q=site:nordbayern.de&hl=de&gl=DE&ceid=DE:de"
# Dutch
RDNL_RSS_URL = "https://news.google.com/rss/search?q=site:rd.nl&hl=nl&gl=NL&ceid=NL:nl"
# Additions from dataset IDs 328-352
# Chinese
GLOBAL_TIMES_CN_RSS_URL = "https://news.google.com/rss/search?q=site:globaltimes.cn&hl=zh-CN&gl=CN&ceid=CN:zh-Hans"
CGTN_CN_RSS_URL = "https://news.google.com/rss/search?q=site:cgtn.com&hl=zh-CN&gl=CN&ceid=CN:zh-Hans"
CHINA_DAILY_CN_RSS_URL = "https://news.google.com/rss/search?q=site:chinadaily.com.cn&hl=zh-CN&gl=CN&ceid=CN:zh-Hans"
SCMP_CN_RSS_URL = "https://news.google.com/rss/search?q=site:scmp.com&hl=zh-CN&gl=CN&ceid=CN:zh-Hans"
EPOCH_TIMES_CN_RSS_URL = "https://news.google.com/rss/search?q=site:epochtimes.com&hl=zh-CN&gl=US&ceid=US:zh-Hans"
ECNS_CN_RSS_URL = "https://news.google.com/rss/search?q=site:ecns.cn&hl=zh-CN&gl=CN&ceid=CN:zh-Hans"
XINHUA_CN_RSS_URL = "https://news.google.com/rss/search?q=site:news.cn&hl=zh-CN&gl=CN&ceid=CN:zh-Hans"
# Korean
CHOSUN_ILBO_RSS_URL = "https://news.google.com/rss/search?q=site:chosun.com&hl=ko&gl=KR&ceid=KR:ko"
YONHAP_RSS_URL = "https://news.google.com/rss/search?q=site:yna.co.kr&hl=ko&gl=KR&ceid=KR:ko"
NAVER_RSS_URL = "https://news.google.com/rss/search?q=site:naver.com&hl=ko&gl=KR&ceid=KR:ko"
DDAILY_RSS_URL = "https://news.google.com/rss/search?q=site:ddaily.co.kr&hl=ko&gl=KR&ceid=KR:ko"
# Hindi
AWAZ_THE_VOICE_RSS_URL = "https://news.google.com/rss/search?q=site:awazthevoice.in&hl=hi&gl=IN&ceid=IN:hi"
# English additions
INTERESTING_ENGINEERING_RSS_URL = "https://news.google.com/rss/search?q=site:interestingengineering.com&hl=en-US&gl=US&ceid=US:en"
AL_MONITOR_RSS_URL = "https://news.google.com/rss/search?q=site:al-monitor.com&hl=en-US&gl=US&ceid=US:en"
FUTURISM_RSS_URL = "https://news.google.com/rss/search?q=site:futurism.com&hl=en-US&gl=US&ceid=US:en"
IFLSCIENCE_RSS_URL = "https://news.google.com/rss/search?q=site:iflscience.com&hl=en-US&gl=US&ceid=US:en"
PHYS_ORG_RSS_URL = "https://news.google.com/rss/search?q=site:phys.org&hl=en-US&gl=US&ceid=US:en"
BLOOMBERG_RSS_URL = "https://news.google.com/rss/search?q=site:bloomberg.com&hl=en-US&gl=US&ceid=US:en"
KOREA_TIMES_RSS_URL = "https://news.google.com/rss/search?q=site:koreatimes.co.kr&hl=en-US&gl=US&ceid=US:en"
KOREA_JOONGANG_DAILY_RSS_URL = "https://news.google.com/rss/search?q=site:koreajoongangdaily.joins.com&hl=en-US&gl=US&ceid=US:en"
FINANCIAL_POST_RSS_URL = "https://news.google.com/rss/search?q=site:financialpost.com&hl=en-US&gl=US&ceid=US:en"
THE_NEWS_MILL_RSS_URL = "https://news.google.com/rss/search?q=site:thenewsmill.com&hl=en-IN&gl=IN&ceid=IN:en"
# Portuguese additions
UOL_RSS_URL = "https://news.google.com/rss/search?q=site:uol.com.br&hl=pt-BR&gl=BR&ceid=BR:pt-419"
CARTACAPITAL_RSS_URL = "https://news.google.com/rss/search?q=site:cartacapital.com.br&hl=pt-BR&gl=BR&ceid=BR:pt-419"
# French additions
GENERATION_NT_RSS_URL = "https://news.google.com/rss/search?q=site:generation-nt.com&hl=fr&gl=FR&ceid=FR:fr"

FACTUALITY_DEFAULT = "high_or_very_high"
GENERIC_QUERY_STOPWORDS = {
    "and", "or", "not",
    # Common English function words. Without these, a query like "memorials for
    # the 25th anniversary" gets 'for'/'the' as match terms, every headline
    # containing them "matches", and the query-based fallback never fires.
    "the", "for", "are", "was", "were", "has", "have", "had", "its", "into",
    "over", "under", "after", "before", "between", "their", "they", "them",
    "who", "how", "why", "when", "where", "does", "did", "will", "would",
    "can", "could", "should", "than", "then", "there", "here", "been",
    "latest", "recent", "today", "news", "update", "updates",
    "ultimas", "ultimos", "reciente", "recientes", "hoy", "noticias",
    "dernier", "derniers", "derniere", "dernieres", "aujourdhui", "nouvelles",
    "sobre", "about", "from", "para", "with", "that", "this",
    "como", "what", "which", "cuando", "donde", "porque", "whose",
    "sur", "avec", "pour", "dans", "quoi", "quel", "quelle", "quelles", "quels",
    "neueste", "nachrichten", "aktuell", "heute", "nieuwste", "nieuws", "vandaag",
    "ostanni", "останні", "novini", "новини", "onovlennya", "оновлення",
    "последние", "новости", "обновления",
    # French / Spanish / German / Dutch function words (accent-folded). Left out
    # on purpose because they are also English words: die, war, son, door, sin.
    "des", "les", "une", "aux", "est", "qui", "que", "par", "pas", "ses", "leur", "leurs",
    "cette", "ces", "mais", "plus", "elle", "ils", "apres", "avant", "entre", "selon",
    "contre", "sans", "sous", "vers", "chez", "comme", "ont", "sont", "etre", "mise", "mises",
    "jour", "direct",
    "las", "los", "una", "uno", "unos", "unas", "del", "por", "con", "sus", "tras", "ante",
    "desde", "hasta", "segun", "contra", "mas", "este", "esta", "estos", "estas", "ese", "esa",
    "ser", "fue", "han", "hay", "ultima", "ultimo", "actualizacion", "actualizaciones",
    "der", "das", "den", "dem", "ein", "eine", "einen", "einem", "einer", "und", "oder", "mit",
    "von", "vom", "zum", "zur", "fur", "auf", "aus", "bei", "nach", "uber", "unter", "vor",
    "gegen", "ist", "sind", "wird", "werden", "haben", "sich", "nicht", "auch", "wie",
    "letzte", "aktuelle", "neuesten",
    "het", "een", "van", "voor", "met", "aan", "bij", "uit", "naar", "tegen", "onder",
    "zijn", "wordt", "worden", "heeft", "niet", "ook", "als", "wat", "dat", "deze", "dit",
    "laatste",
}
HIGH_SIGNAL_GENERIC_TERMS = {
    "super", "bowl", "world", "cup", "game", "match", "partido",
    "stadium", "stadiums", "estadio", "estadios", "football", "futbol",
    "election", "elections", "eleccion", "elecciones", "political", "politics",
    "latin", "latino", "latina", "americano", "americanos", "american", "america"
}
LATAM_INTENT_TERMS = {
    "latam", "latinoamerica", "latinoamericano", "latinoamericanos",
    "latinoamericana", "latinoamericanas", "latinamerica", "latinamerican",
    "latinamericans"
}
LATAM_MATCH_TERMS = LATAM_INTENT_TERMS | {
    "argentina", "mexico", "chile", "peru", "colombia", "brasil", "brazil",
    "ecuador", "bolivia", "uruguay", "paraguay", "venezuela", "cuba", "panama",
    "guatemala", "honduras", "nicaragua", "salvador", "dominicana", "dominican",
    "latino", "latina", "latinoamericanos", "latinoamericanas"
}

GOOGLE_NEWS_LOCALE_BY_LANGUAGE = {
    "en": ("en-US", "US", "US:en"),
    "es": ("es-419", "US", "US:es-419"),
    "fr": ("fr", "FR", "FR:fr"),
    "de": ("de", "DE", "DE:de"),
    "nl": ("nl", "NL", "NL:nl"),
    "pt": ("pt-BR", "BR", "BR:pt-419"),
    "uk": ("uk", "UA", "UA:uk"),
    "ru": ("ru", "RU", "RU:ru"),
    "ro": ("ro", "RO", "RO:ro"),
    "it": ("it", "IT", "IT:it"),
    "tr": ("tr", "TR", "TR:tr"),
    "zh": ("zh-CN", "CN", "CN:zh-Hans"),
    "ko": ("ko", "KR", "KR:ko"),
    "hi": ("hi", "IN", "IN:hi"),
}

SOURCE_TO_LANGUAGE_CODE = {
    "english": "en",
    "spanish": "es",
    "french": "fr",
    "german": "de",
    "dutch": "nl",
    "portuguese": "pt",
    "ukrainian": "uk",
    "russian": "ru",
    "romanian": "ro",
    "italian": "it",
    "turkish": "tr",
    "chinese": "zh",
    "korean": "ko",
    "hindi": "hi",
}

DEFAULT_QUERY_RECENCY_DAYS = max(
    1,
    min(
        365,
        int(str(os.getenv("NEWSNERD_DEFAULT_RECENCY_DAYS", "7")).strip() or "7"),
    ),
)

STRICT_CURATED_MODE = str(os.getenv("NEWSNERD_STRICT_CURATED_SOURCES", "0")).strip().lower() in {
    "1", "true", "yes", "on"
}
FALLBACK_MIN_MATCH_COUNT = max(1, int(str(os.getenv("NEWSNERD_FALLBACK_MIN_MATCH_COUNT", "2")).strip() or "2"))
FALLBACK_MIN_MATCH_RATIO = max(0.0, min(1.0, float(str(os.getenv("NEWSNERD_FALLBACK_MIN_MATCH_RATIO", "0.08")).strip() or "0.08")))
SOURCE_DIVERSITY_CAP_RATIO = max(0.15, min(0.8, float(str(os.getenv("NEWSNERD_SOURCE_DIVERSITY_CAP_RATIO", "0.35")).strip() or "0.35")))

FEED_CIRCUIT_BREAKER_THRESHOLD = max(2, int(str(os.getenv("NEWSNERD_FEED_CB_THRESHOLD", "3")).strip() or "3"))
FEED_CIRCUIT_BREAKER_COOLDOWN_SECS = max(60, int(str(os.getenv("NEWSNERD_FEED_CB_COOLDOWN_SECS", "600")).strip() or "600"))
FEED_CIRCUIT_STATE = {}
CANONICAL_URL_CACHE = {}
RETRIEVAL_LOG_ENABLED = (
    str(os.getenv("NEWSNERD_RETRIEVAL_LOG_ENABLED", "1")).strip().lower()
    not in {"0", "false", "no", "off"}
)
RETRIEVAL_LOG_PATH = Path(__file__).with_name("retrieval_pipeline_debug.jsonl")
_RETRIEVAL_LOG_LOCK = threading.Lock()

try:
    from deep_translator import GoogleTranslator
except Exception:
    GoogleTranslator = None


class NoSourceMatchError(Exception):
    """Raised when no source is configured for the selected language and factuality."""


def _normalize_ascii(value):
    return unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode("ascii")


def _utc_now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _article_log_view(article):
    article = article or {}
    return {
        "title": str(article.get("title_original") or article.get("title") or "")[:220],
        "url": str(article.get("url") or ""),
        "source": str(article.get("source") or ""),
        "publishedAt": str(article.get("publishedAt") or ""),
        "source_language": str(article.get("source_language") or ""),
        "source_factuality": str(article.get("source_factuality") or ""),
    }


def _append_retrieval_log(payload):
    if not RETRIEVAL_LOG_ENABLED:
        return
    if not isinstance(payload, dict):
        return
    event = dict(payload)
    event["logged_at"] = _utc_now_iso()
    line = json.dumps(event, ensure_ascii=False)
    try:
        RETRIEVAL_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with _RETRIEVAL_LOG_LOCK:
            with RETRIEVAL_LOG_PATH.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
    except Exception:
        # Logging must never break retrieval.
        return


def _normalize_source_name_key(source_name):
    ascii_name = _normalize_ascii(source_name).strip().lower()
    return re.sub(r"[^a-z0-9]+", "", ascii_name)


def _load_source_readership_map():
    csv_candidates = [
        Path(__file__).with_name("source_daily_visits_simple_all352_filled.csv"),
        Path(__file__).with_name("source_daily_visits_simple_all327_filled.csv"),
    ]
    csv_path = next((candidate for candidate in csv_candidates if candidate.exists()), csv_candidates[0])
    mapping = {}
    if not csv_path.exists():
        return mapping

    try:
        with csv_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                source_name = str((row or {}).get("source") or "").strip()
                if not source_name:
                    continue
                key = _normalize_source_name_key(source_name)
                if not key:
                    continue
                try:
                    daily_visits = float(str((row or {}).get("daily_visits") or "0").replace(",", ""))
                except Exception:
                    daily_visits = 0.0
                if daily_visits < 0:
                    daily_visits = 0.0
                mapping[key] = max(mapping.get(key, 0.0), daily_visits)
    except Exception as exc:
        print(f"[ReadershipMap] Failed to load readership CSV: {exc}")
        return {}

    return mapping


SOURCE_READERSHIP_MAP = _load_source_readership_map()
SOURCE_READERSHIP_KEY_ALIASES = {
    "wbaltv": "wbal",
    "radiocanadafr": "radiocanada",
}
SOURCE_READERSHIP_BYPASS_KEYS = {"gnewsapi", "newsapi"}


def _normalize_readership_min_daily(readership_min_daily, default_value=0):
    try:
        value = int(str(readership_min_daily).strip())
    except Exception:
        value = int(default_value)
    return max(0, min(20000000, value))


def _normalize_readership_max_daily(readership_max_daily, default_value=20000000):
    try:
        value = int(str(readership_max_daily).strip())
    except Exception:
        value = int(default_value)
    return max(0, min(20000000, value))


def _resolve_source_daily_visits(source_name):
    key = _normalize_source_name_key(source_name)
    if not key:
        return 0.0
    if key in SOURCE_READERSHIP_MAP:
        return float(SOURCE_READERSHIP_MAP[key])
    alias = SOURCE_READERSHIP_KEY_ALIASES.get(key)
    if alias and alias in SOURCE_READERSHIP_MAP:
        return float(SOURCE_READERSHIP_MAP[alias])
    return 0.0


def _apply_readership_threshold_to_source_profiles(
    source_profiles,
    readership_min_daily=0,
    readership_max_daily=20000000,
):
    min_threshold = _normalize_readership_min_daily(readership_min_daily, default_value=0)
    max_threshold = _normalize_readership_max_daily(readership_max_daily, default_value=20000000)
    if max_threshold < min_threshold:
        max_threshold = min_threshold
    filtered_profiles = []
    for profile in source_profiles or []:
        profile_name = str((profile or {}).get("name") or "").strip()
        profile_key = _normalize_source_name_key(profile_name)
        daily_visits = _resolve_source_daily_visits(profile_name)

        if profile_key in SOURCE_READERSHIP_BYPASS_KEYS:
            kept = dict(profile or {})
            kept["daily_visits"] = daily_visits
            filtered_profiles.append(kept)
            continue

        if min_threshold <= daily_visits <= max_threshold:
            kept = dict(profile or {})
            kept["daily_visits"] = daily_visits
            filtered_profiles.append(kept)

    return filtered_profiles


def _normalize_source_language(source_language):
    value = _normalize_ascii(source_language).strip().lower()
    if value in {"es", "spanish", "espanol", "castellano"}:
        return "spanish"
    if value in {"fr", "french", "francais", "francese"}:
        return "french"
    if value in {"de", "german", "deutsch"}:
        return "german"
    if value in {"nl", "dutch", "nederlands"}:
        return "dutch"
    if value in {"pt", "portuguese", "portugues", "brasil", "brazilian_portuguese"}:
        return "portuguese"
    if value in {"uk", "ua", "ukrainian", "ukrainska", "ukrainsky"}:
        return "ukrainian"
    if value in {"ru", "russian", "russkiy"}:
        return "russian"
    if value in {"ro", "romanian", "romana", "romana"}:
        return "romanian"
    if value in {"it", "italian", "italiano"}:
        return "italian"
    if value in {"tr", "turkish", "turkce"}:
        return "turkish"
    if value in {"zh", "chinese", "mandarin", "zh_cn", "zh_hans", "zh_hant"}:
        return "chinese"
    if value in {"ko", "korean", "hangul"}:
        return "korean"
    if value in {"hi", "hindi"}:
        return "hindi"
    return "english"


def _normalize_factuality(factuality):
    value = _normalize_ascii(factuality).strip().lower().replace(" ", "_").replace("-", "_")
    if value in {"", "default", "all", "high_or_very_high", "high+very_high"}:
        return FACTUALITY_DEFAULT
    if value in {"very_high", "veryhigh", "very"}:
        return "very_high"
    if value in {"high"}:
        return "high"
    if value in {"low"}:
        return "low"
    if value in {"very_low", "verylow"}:
        return "very_low"
    if value in {"mixed", "mix"}:
        return "mixed"
    if value in {"unknown", "unk"}:
        return "unknown"
    return FACTUALITY_DEFAULT


def _fold_latin_accents(text):
    """élections -> elections, für -> fur; other scripts (Cyrillic й, Devanagari) unchanged."""
    out = []
    for ch in unicodedata.normalize("NFD", str(text or "")):
        if unicodedata.combining(ch) and out and "a" <= out[-1].lower() <= "z":
            continue
        out.append(ch)
    return unicodedata.normalize("NFC", "".join(out))


def _normalize_text(value):
    text = html.unescape(str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = unicodedata.normalize("NFKC", text).casefold()
    return re.sub(r"\s+", " ", text).strip()


def _normalize_recency_days(recency_days, default_days=DEFAULT_QUERY_RECENCY_DAYS):
    try:
        value = int(str(recency_days).strip())
    except Exception:
        value = int(default_days)
    return max(0, min(365, value))


def _normalize_recency_window(recency_days_min=None, recency_days_max=None, default_days=DEFAULT_QUERY_RECENCY_DAYS):
    """
    Normalize a recency window as inclusive day offsets from publication date.
    The lower bound is the minimum age in days and the upper bound is the maximum age in days.
    """
    default_max = _normalize_recency_days(default_days, default_days=DEFAULT_QUERY_RECENCY_DAYS)
    if recency_days_min is None and recency_days_max is None:
        return 0, default_max

    try:
        min_value = _normalize_recency_days(recency_days_min, default_days=0)
    except Exception:
        min_value = 0
    try:
        max_value = _normalize_recency_days(recency_days_max, default_days=default_max)
    except Exception:
        max_value = default_max

    if recency_days_min is None:
        min_value = 0
    if recency_days_max is None:
        max_value = default_max
    if max_value < min_value:
        min_value, max_value = max_value, min_value
    return min_value, max_value


def _parse_article_datetime(published_at):
    text = str(published_at or "").strip()
    if not text:
        return None

    candidates = []
    try:
        candidates.append(parsedate_to_datetime(text))
    except Exception:
        pass

    iso_text = text.replace("Z", "+00:00")
    try:
        candidates.append(datetime.fromisoformat(iso_text))
    except Exception:
        pass

    for candidate in candidates:
        if candidate is None:
            continue
        if getattr(candidate, "tzinfo", None) is None:
            candidate = candidate.replace(tzinfo=timezone.utc)
        return candidate.astimezone(timezone.utc)
    return None


def _article_age_days(published_at, reference_dt=None):
    dt = _parse_article_datetime(published_at)
    if dt is None:
        return None
    reference_dt = reference_dt or datetime.now(timezone.utc)
    delta_seconds = max(0.0, (reference_dt - dt).total_seconds())
    return int(delta_seconds // 86400)


def _filter_articles_by_recency_window(articles, recency_days_min=None, recency_days_max=None):
    normalized_min, normalized_max = _normalize_recency_window(
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max,
    )
    now = datetime.now(timezone.utc)
    kept = []
    missing_or_unparsed = 0
    too_old = 0
    too_new = 0

    for article in articles or []:
        age_days = _article_age_days((article or {}).get("publishedAt"), reference_dt=now)
        if age_days is None:
            missing_or_unparsed += 1
            continue
        if age_days < normalized_min:
            too_new += 1
            continue
        # age_days is floored, so "> max" alone would let a 2.9-day-old article
        # through a 2-day window. Compare real elapsed time against the upper
        # bound ("Today" = max 0 = last 24 hours).
        published_dt = _parse_article_datetime((article or {}).get("publishedAt"))
        if published_dt is not None:
            elapsed_days = max(0.0, (now - published_dt).total_seconds() / 86400)
            if elapsed_days > max(1, normalized_max):
                too_old += 1
                continue
        elif age_days > normalized_max:
            too_old += 1
            continue
        kept.append(article)

    return kept, {
        "input_count": len(articles or []),
        "kept_count": len(kept),
        "dropped_count": max(0, len(articles or []) - len(kept)),
        "missing_or_unparsed_count": missing_or_unparsed,
        "too_new_count": too_new,
        "too_old_count": too_old,
        "recency_days_min": normalized_min,
        "recency_days_max": normalized_max,
    }


def _filter_scored_items_by_recency_window(scored_items, recency_days_min=None, recency_days_max=None):
    item_list = [item for item, _score, _hs, _ls in (scored_items or [])]
    kept_items, recency_stats = _filter_articles_by_recency_window(
        item_list,
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max,
    )
    kept_ids = {id(item) for item in kept_items}
    filtered_scored_items = [
        (item, score, hs, ls)
        for item, score, hs, ls in (scored_items or [])
        if id(item) in kept_ids
    ]
    return filtered_scored_items, recency_stats


def _root_domain(hostname):
    host = str(hostname or "").strip().lower().strip(".")
    if host.startswith("www."):
        host = host[4:]
    if not host:
        return ""
    parts = [part for part in host.split(".") if part]
    if len(parts) <= 2:
        return host
    multi_part_tlds = {"co.uk", "com.au", "com.br", "co.nz", "co.in", "com.mx"}
    tail2 = ".".join(parts[-2:])
    tail3 = ".".join(parts[-3:])
    if tail2 in multi_part_tlds and len(parts) >= 3:
        return tail3
    return tail2


def _extract_site_domains_from_google_query_url(feed_url):
    domains = set()
    parsed = urlparse(str(feed_url or ""))
    query_text = parse_qs(parsed.query or "").get("q", [""])[0]
    query_text = unquote(str(query_text or ""))
    for match in re.findall(r"site:([^\s]+)", query_text, flags=re.IGNORECASE):
        raw = str(match or "").strip().strip("()")
        if not raw:
            continue
        if "://" in raw:
            host = (urlparse(raw).hostname or "").strip().lower()
        else:
            host = raw.split("/")[0].strip().lower()
        host = host.lstrip(".")
        if host.startswith("www."):
            host = host[4:]
        if not host:
            continue
        domains.add(host)
        root = _root_domain(host)
        if root:
            domains.add(root)
    return domains


def _extract_allowed_domains_from_source_profiles(source_profiles):
    domains = set()
    for profile in source_profiles or []:
        for url in (profile or {}).get("urls", []) or []:
            parsed = urlparse(str(url or ""))
            host = (parsed.hostname or "").strip().lower()
            if not host:
                continue
            if host == "news.google.com":
                domains.update(_extract_site_domains_from_google_query_url(url))
                continue
            if host.startswith("www."):
                host = host[4:]
            domains.add(host)
            root = _root_domain(host)
            if root:
                domains.add(root)
    return domains


def _extract_article_domain(url_value):
    parsed = urlparse(str(url_value or ""))
    host = (parsed.hostname or "").strip().lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def _is_article_domain_allowed(url_value, allowed_domains):
    if not allowed_domains:
        return True
    host = _extract_article_domain(url_value)
    if not host:
        return False
    root = _root_domain(host)
    if host in allowed_domains or root in allowed_domains:
        return True
    for domain in allowed_domains:
        normalized = str(domain or "").strip().lower().lstrip(".")
        if not normalized:
            continue
        if host.endswith(f".{normalized}"):
            return True
    return False


def _split_text_for_translation(text, max_chunk_size=3500):
    """
    Build translation-safe chunks with a strict upper bound.
    Handles long single-line text by splitting by sentence first, then by fixed-width blocks.
    """
    max_chunk_size = max(500, min(int(max_chunk_size or 3500), 4500))
    text_value = str(text or "")
    if not text_value:
        return []

    # Normalize whitespace but preserve intentional line breaks where available.
    lines = text_value.splitlines() or [text_value]
    segments = []
    for line in lines:
        line = str(line or "").strip()
        if not line:
            continue

        if len(line) <= max_chunk_size:
            segments.append(line)
            continue

        # First split large lines by sentence-ish boundaries.
        sentence_parts = re.split(r"(?<=[\.\!\?\;\:])\s+", line)
        for part in sentence_parts:
            part = str(part or "").strip()
            if not part:
                continue
            if len(part) <= max_chunk_size:
                segments.append(part)
                continue

            # If still too large, hard-split into fixed-size windows.
            start = 0
            while start < len(part):
                segments.append(part[start:start + max_chunk_size])
                start += max_chunk_size

    chunks = []
    current = ""
    for segment in segments:
        candidate = f"{current}\n{segment}".strip() if current else segment
        if len(candidate) <= max_chunk_size:
            current = candidate
        else:
            if current:
                chunks.append(current)
            current = segment
    if current:
        chunks.append(current)
    return chunks

def _normalize_translation_text(value):
    text = str(value or "").strip().lower()
    if not text:
        return ""
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"[^a-z0-9\u0400-\u04FF\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text

def _looks_untranslated_output(source_text, translated_text, target_language):
    if target_language in {"en", "auto"}:
        return False

    source_norm = _normalize_translation_text(source_text)
    translated_norm = _normalize_translation_text(translated_text)
    if not translated_norm:
        return True
    if not source_norm:
        return False

    # For Cyrillic targets, we expect visible Cyrillic output.
    if target_language in {"ru", "uk"}:
        cyrillic_chars = len(re.findall(r"[\u0400-\u04FF]", translated_text or ""))
        has_source_latin = bool(re.search(r"[A-Za-z]{3,}", source_text or ""))
        if has_source_latin and cyrillic_chars < 3:
            return True
        if cyrillic_chars >= 20:
            return False

    # Very short segments are noisy; avoid false positives.
    if len(source_norm) < 120:
        return False

    similarity = SequenceMatcher(
        None,
        source_norm[:6000],
        translated_norm[:6000],
    ).ratio()

    return similarity >= 0.90

def _translate_chunk_google_http(chunk, target_language, source_language="auto"):
    """
    Fallback Google Translate path via translate.googleapis.com.
    """
    if not chunk:
        return ""

    params = {
        "client": "gtx",
        "sl": source_language or "auto",
        "tl": target_language,
        "dt": "t",
        "q": chunk,
    }
    response = requests.get(
        "https://translate.googleapis.com/translate_a/single",
        params=params,
        timeout=20,
    )
    response.raise_for_status()
    payload = response.json()
    translated_segments = []
    if isinstance(payload, list) and payload and isinstance(payload[0], list):
        for item in payload[0]:
            if isinstance(item, list) and item and isinstance(item[0], str):
                translated_segments.append(item[0])
    return html.unescape("".join(translated_segments).strip())


_translation_metrics_lock = threading.Lock()
_translation_metrics_by_session = {}
_translation_context = threading.local()


def reset_translation_metrics_session(session_id):
    session_key = str(session_id or "").strip()
    if not session_key:
        return
    with _translation_metrics_lock:
        _translation_metrics_by_session[session_key] = {
            "total_seconds": 0.0,
            "calls": 0,
            "translated_calls": 0,
            "by_pair": {},
            "by_source_language": {},
            "by_phase": {},
            "by_label": {},
        }


def set_translation_metrics_context(session_id=None, phase=None, source_language=None, label=None):
    _translation_context.session_id = str(session_id or "").strip()
    _translation_context.phase = str(phase or "").strip() or "unspecified"
    _translation_context.source_language = str(source_language or "").strip().lower() or "unknown"
    _translation_context.label = str(label or "").strip() or ""


def clear_translation_metrics_context():
    for attr in ("session_id", "phase", "source_language", "label"):
        if hasattr(_translation_context, attr):
            delattr(_translation_context, attr)


def get_translation_metrics_snapshot(session_id):
    session_key = str(session_id or "").strip()
    if not session_key:
        return {}
    with _translation_metrics_lock:
        metrics = _translation_metrics_by_session.get(session_key) or {}
        return copy.deepcopy(metrics)


def _record_translation_metric(source_language, target_language, elapsed_seconds, translated, label=None):
    session_key = str(getattr(_translation_context, "session_id", "") or "").strip()
    if not session_key:
        return
    phase = str(getattr(_translation_context, "phase", "unspecified") or "unspecified").strip()
    context_source = str(getattr(_translation_context, "source_language", "unknown") or "unknown").strip().lower()
    context_label = str(getattr(_translation_context, "label", "") or "").strip()
    metric_label = str(label or context_label or "").strip() or "unspecified"
    src = str(source_language or "auto").strip().lower() or "auto"
    tgt = str(target_language or "").strip().lower() or "en"
    pair_key = f"{src}->{tgt}"

    with _translation_metrics_lock:
        metrics = _translation_metrics_by_session.setdefault(
            session_key,
            {
                "total_seconds": 0.0,
                "calls": 0,
                "translated_calls": 0,
                "by_pair": {},
                "by_source_language": {},
                "by_phase": {},
                "by_label": {},
            },
        )
        metrics["total_seconds"] = float(metrics.get("total_seconds", 0.0)) + float(elapsed_seconds or 0.0)
        metrics["calls"] = int(metrics.get("calls", 0)) + 1
        if translated:
            metrics["translated_calls"] = int(metrics.get("translated_calls", 0)) + 1

        pair_entry = metrics["by_pair"].setdefault(
            pair_key, {"seconds": 0.0, "calls": 0, "translated_calls": 0}
        )
        pair_entry["seconds"] = float(pair_entry.get("seconds", 0.0)) + float(elapsed_seconds or 0.0)
        pair_entry["calls"] = int(pair_entry.get("calls", 0)) + 1
        if translated:
            pair_entry["translated_calls"] = int(pair_entry.get("translated_calls", 0)) + 1

        source_entry = metrics["by_source_language"].setdefault(
            context_source, {"seconds": 0.0, "calls": 0, "translated_calls": 0}
        )
        source_entry["seconds"] = float(source_entry.get("seconds", 0.0)) + float(elapsed_seconds or 0.0)
        source_entry["calls"] = int(source_entry.get("calls", 0)) + 1
        if translated:
            source_entry["translated_calls"] = int(source_entry.get("translated_calls", 0)) + 1

        phase_entry = metrics["by_phase"].setdefault(
            phase, {"seconds": 0.0, "calls": 0, "translated_calls": 0}
        )
        phase_entry["seconds"] = float(phase_entry.get("seconds", 0.0)) + float(elapsed_seconds or 0.0)
        phase_entry["calls"] = int(phase_entry.get("calls", 0)) + 1
        if translated:
            phase_entry["translated_calls"] = int(phase_entry.get("translated_calls", 0)) + 1

        label_entry = metrics["by_label"].setdefault(
            metric_label, {"seconds": 0.0, "calls": 0, "translated_calls": 0}
        )
        label_entry["seconds"] = float(label_entry.get("seconds", 0.0)) + float(elapsed_seconds or 0.0)
        label_entry["calls"] = int(label_entry.get("calls", 0)) + 1
        if translated:
            label_entry["translated_calls"] = int(label_entry.get("translated_calls", 0)) + 1


_GOOGLE_BLOCK_SECONDS = 30 * 60
_google_blocked_until = 0.0


def _note_google_failure(exc):
    """Google's free endpoints answer 429 when rate limited; skip them for a while."""
    global _google_blocked_until
    message = str(exc)
    status = getattr(getattr(exc, "response", None), "status_code", None)
    if status == 429 or "429" in message or "too many" in message.lower():
        if time.time() >= _google_blocked_until:
            print(f"[Translate] Google rate limited; using OpenAI for {_GOOGLE_BLOCK_SECONDS // 60} minutes")
        _google_blocked_until = time.time() + _GOOGLE_BLOCK_SECONDS


def _google_translate_blocked():
    return time.time() < _google_blocked_until


def _normalize_google_translate_language_code(language_code):
    normalized = str(language_code or "").strip()
    google_code_map = {
        "zh": "zh-CN",
        "zh-hans": "zh-CN",
        "zh_cn": "zh-CN",
        "zh-cn": "zh-CN",
        "zh-hant": "zh-TW",
        "zh_tw": "zh-TW",
        "zh-tw": "zh-TW",
    }
    return google_code_map.get(normalized.casefold(), normalized)


def translate_text_google(text, target_language="en", source_language="auto"):
    """
    Translate text: cache, then Google Translate (unless rate limited), then
    OpenAI (openai_translation). NEWSNERD_TRANSLATOR picks auto|openai|google.
    Returns original text on failure.
    """
    translation_start = time.perf_counter()
    if not text:
        return ""
    source_language = _normalize_google_translate_language_code(source_language)
    target_language = _normalize_google_translate_language_code(target_language)
    if source_language == target_language:
        return text

    translated_output = openai_translation.cache_get(text, source_language, target_language)
    if translated_output is None:
        translator_mode = openai_translation.mode()
        if translator_mode != "openai" and not _google_translate_blocked():
            translated_output = _translate_text_google_only(text, target_language, source_language)
            changed = _normalize_translation_text(str(text)) != _normalize_translation_text(translated_output)
            if changed:
                openai_translation.cache_put(text, source_language, target_language, translated_output)
            elif translator_mode != "google" and _google_translate_blocked():
                translated_output = None  # Google refused; let OpenAI try
        if translated_output is None and translator_mode != "google":
            translated_output = openai_translation.translate_one(text, source_language, target_language)
        if translated_output is None:
            translated_output = str(text)

    elapsed_seconds = max(0.0, time.perf_counter() - translation_start)
    translated_flag = _normalize_translation_text(str(text or "")) != _normalize_translation_text(translated_output)
    _record_translation_metric(
        source_language=source_language,
        target_language=target_language,
        elapsed_seconds=elapsed_seconds,
        translated=translated_flag,
    )
    return translated_output


def prime_translations(texts, target_language="en", source_language="auto"):
    """Translate many strings in one OpenAI request so later translate_text_google calls hit the cache.

    Used before headline loops. Skipped when Google is working (auto mode probes
    it with the first string) or NEWSNERD_TRANSLATOR=google; failures are ignored
    (per-string calls still run).
    """
    source_language = _normalize_google_translate_language_code(source_language)
    target_language = _normalize_google_translate_language_code(target_language)
    translator_mode = openai_translation.mode()
    if source_language == target_language or translator_mode == "google":
        return
    texts = [str(t) for t in texts if t and str(t).strip()]
    if translator_mode == "auto" and not _google_translate_blocked():
        if not texts:
            return
        # Probe Google with the first string; if it refuses, batch the rest with OpenAI.
        translate_text_google(texts[0], target_language, source_language)
        if not _google_translate_blocked():
            return
        texts = texts[1:]
    if texts:
        try:
            openai_translation.translate_batch(texts, source_language, target_language)
        except Exception as exc:
            print(f"[Translate] OpenAI batch priming failed: {exc}")


_DESCRIPTION_TRANSLATION_CHARS = 700


def _trim_description_for_translation(text, max_chars=_DESCRIPTION_TRANSLATION_CHARS):
    """Some feeds put the whole article in <description>; translate only its opening.

    The full article is fetched and read separately, so the description only
    needs to show what the article is about.
    """
    text = str(text or "").strip()
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars]
    sentence_end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "), cut.rfind("。"))
    if sentence_end >= max_chars // 2:
        return cut[: sentence_end + 1].strip()
    return cut.rsplit(" ", 1)[0].strip() + "…"


def _translate_text_google_only(text, target_language="en", source_language="auto"):
    """
    Translate text using Google Translate via deep_translator.
    Returns original text on failure.
    """
    if not text:
        return ""
    translated_chunks = []
    source_candidates = [source_language or "auto", "auto"]
    if target_language in {"ru", "uk"} and re.search(r"[A-Za-z]{3,}", str(text or "")):
        source_candidates.insert(0, "en")
    source_candidates = [
        src for idx, src in enumerate(source_candidates)
        if src and src not in source_candidates[:idx]
    ]

    for chunk in _split_text_for_translation(text):
        translated_chunk = ""
        fallback_chunk = ""

        # First pass: deep_translator Google client.
        if GoogleTranslator is not None:
            for src in source_candidates:
                try:
                    translator = GoogleTranslator(source=src, target=target_language)
                    candidate = translator.translate(chunk)
                    if candidate and not fallback_chunk:
                        fallback_chunk = candidate
                    if candidate and not _looks_untranslated_output(chunk, candidate, target_language):
                        translated_chunk = candidate
                        break
                except Exception as exc:
                    _note_google_failure(exc)
                    print(
                        f"[GoogleTranslate] deep_translator failed "
                        f"(src={src}, tl={target_language}): {exc}"
                    )
            if translated_chunk:
                translated_chunks.append(translated_chunk)
                continue

        # Second pass: direct Google endpoint fallback.
        for src in source_candidates:
            try:
                candidate = _translate_chunk_google_http(
                    chunk,
                    target_language=target_language,
                    source_language=src,
                )
                if candidate and not fallback_chunk:
                    fallback_chunk = candidate
                if candidate and not _looks_untranslated_output(chunk, candidate, target_language):
                    translated_chunk = candidate
                    break
            except Exception as exc:
                _note_google_failure(exc)
                print(
                    f"[GoogleTranslate] HTTP fallback failed "
                    f"(src={src}, tl={target_language}): {exc}"
                )

        if translated_chunk:
            translated_chunks.append(translated_chunk)
            continue

        # Last resort: keep best available translated candidate if it changed meaningfully.
        if fallback_chunk and not _looks_untranslated_output(chunk, fallback_chunk, target_language):
            translated_chunks.append(fallback_chunk)
        else:
            translated_chunks.append(chunk)

    return "\n".join(translated_chunks).strip()


def _collect_english_articles(query_list, article_counter=30, return_stats=False):
    """
    English mode:
    Use NewsAPI and GNews (both treated as high factuality).
    """
    gnews_api_key = os.getenv("GNEWS_API_KEY")
    news_api_key = os.getenv("NEWS_API_KEY")

    gnews_url = "https://gnews.io/api/v4/search"
    newsapi = NewsApiClient(api_key=news_api_key) if news_api_key else None

    articles_collected = []
    seen_titles = set()

    _, translated_queries, _ = _prepare_queries_for_source_language(query_list, "en")

    for query in translated_queries:
        query = str(query).strip()
        if not query:
            continue

        if gnews_api_key:
            try:
                gnews_params = {
                    "q": query,
                    "lang": "en",
                    "sortby": "publishedAt",
                    "max": article_counter,
                    "token": gnews_api_key,
                }
                response = requests.get(gnews_url, params=gnews_params, timeout=20)
                response.raise_for_status()
                gnews_data = response.json()

                for article in gnews_data.get("articles", []):
                    title = article.get("title") or "Untitled"
                    if isinstance(title, str) and title not in seen_titles:
                        articles_collected.append(
                            {
                                "title": title,
                                "description": article.get("description", ""),
                                "url": article.get("url", ""),
                                "publishedAt": article.get("publishedAt", ""),
                                "source": (article.get("source") or {}).get("name", "GNews"),
                                "source_language": "en",
                                "source_factuality": "high",
                                "thumbnail_url": article.get("image", "") or article.get("urlToImage", ""),
                                "image_url": article.get("image", "") or article.get("urlToImage", ""),
                            }
                        )
                        seen_titles.add(title)

                time.sleep(1)
            except Exception as exc:
                print(f"[GNews] Error for query '{query}': {exc}")

        if newsapi:
            try:
                newsapi_response = newsapi.get_everything(
                    q=query,
                    language="en",
                    sort_by="publishedAt",
                    page_size=article_counter,
                )
                for article in newsapi_response.get("articles", []):
                    title = article.get("title")
                    if title and title not in seen_titles:
                        articles_collected.append(
                            {
                                "title": title,
                                "description": article.get("description", ""),
                                "url": article.get("url", ""),
                                "publishedAt": article.get("publishedAt", ""),
                                "source": (article.get("source") or {}).get("name", "NewsAPI"),
                                "source_language": "en",
                                "source_factuality": "high",
                                "thumbnail_url": article.get("urlToImage", "") or article.get("image", ""),
                                "image_url": article.get("urlToImage", "") or article.get("image", ""),
                            }
                        )
                        seen_titles.add(title)
            except Exception as exc:
                print(f"[NewsAPI] Error for query '{query}': {exc}")

    output = articles_collected[:article_counter]
    if return_stats:
        return output, {
            "raw_items_fetched": len(articles_collected),
            "items_after_query_filter": len(output),
            "items_after_output_cap": len(output),
            "source_raw_counts": dict(Counter(str(item.get("source") or "") for item in articles_collected)),
        }
    return output


def _collect_english_rss_articles(
    query_list,
    source_profiles,
    article_counter=30,
    return_stats=False,
    recency_days_min=None,
    recency_days_max=None,
):
    """
    English RSS mode (used for low/very_low factuality tiers).
    """
    _, translated_queries, query_terms = _prepare_queries_for_source_language(
        query_list, "en"
    )

    collector_runtime_stats = {"source_errors": [], "circuit_skips": [], "source_raw_counts": {}}
    all_items = []
    for profile in source_profiles:
        all_items.extend(
            _collect_rss_items_from_urls(
                profile["urls"],
                source_name=profile["name"],
                source_language="en",
                source_factuality=profile["factuality"],
                stats_bucket=collector_runtime_stats,
            )
        )

    if not all_items:
        if return_stats:
            return [], _merge_collector_stats(
                _build_collector_stats([], [], []),
                collector_runtime_stats,
            )
        return []

    scored_items = []
    for item in all_items:
        searchable_text = _normalize_text(
            f"{item.get('title_original', '')} {item.get('description_original', '')}"
        )
        match_score, high_signal_score, latam_score = _score_item_match(searchable_text, query_terms)
        scored_items.append((item, match_score, high_signal_score, latam_score))

    filtered_items = _filter_scored_items(scored_items, query_terms) if query_terms else scored_items

    if not filtered_items:
        if query_terms:
            if return_stats:
                return [], _build_collector_stats(all_items, [], [])
            return []
        filtered_items = [(item, 0, 0, 0) for item in all_items]

    filtered_items, recency_stats = _filter_scored_items_by_recency_window(
        filtered_items,
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max,
    )
    if not filtered_items:
        if return_stats:
            stats = _merge_collector_stats(
                _build_collector_stats(all_items, [], []),
                collector_runtime_stats,
            )
            stats["pretranslation_recency_filter"] = recency_stats
            return [], stats
        return []

    filtered_items.sort(
        key=lambda pair: (pair[2], pair[1], pair[0].get("publishedAt", "")),
        reverse=True
    )

    seen_keys = set()
    output = []
    for item, _score, _hs, _ls in filtered_items:
        dedup_key = (item.get("title_original", ""), item.get("url", ""))
        if dedup_key in seen_keys:
            continue
        output.append(
            {
                "title": item.get("title_original", ""),
                "title_original": item.get("title_original", ""),
                "description": item.get("description_original", ""),
                "description_original": item.get("description_original", ""),
                "url": item.get("url", ""),
                "publishedAt": item.get("publishedAt", ""),
                "source": item.get("source", "English RSS"),
                "source_language": "en",
                "source_factuality": item.get("source_factuality", "unknown"),
            }
        )
        seen_keys.add(dedup_key)
        if len(output) >= article_counter:
            break

    stats = _merge_collector_stats(
        _build_collector_stats(all_items, filtered_items, output),
        collector_runtime_stats,
    )
    stats["pretranslation_recency_filter"] = recency_stats
    if return_stats:
        return output, stats
    return output


TRACKING_QUERY_PARAMS = {
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
    "ocid",
    "ref",
    "source",
}


def _canonical_article_url_for_dedupe(url):
    raw = str(url or "").strip()
    if not raw:
        return ""
    try:
        parsed = urlparse(raw)
        host = (parsed.netloc or "").lower().strip()
        if host.startswith("www."):
            host = host[4:]
        path = (parsed.path or "").rstrip("/")
        query_pairs = []
        for key, values in parse_qs(parsed.query, keep_blank_values=True).items():
            normalized_key = str(key or "").lower()
            if normalized_key.startswith("utm_") or normalized_key in TRACKING_QUERY_PARAMS:
                continue
            for value in values:
                query_pairs.append((key, value))
        query = urlencode(sorted(query_pairs), doseq=True)
        return f"{host}{path}{'?' + query if query else ''}".lower()
    except Exception:
        return raw.lower()


def _title_dedupe_key(title):
    normalized_title = _normalize_text(title)
    token_count = len(re.findall(r"[^\W_]{3,}", normalized_title, flags=re.UNICODE))
    # Short labels such as "Live updates" can describe different stories.
    # Only collapse substantial matching headlines, which are usually syndication duplicates.
    if len(normalized_title) >= 40 and token_count >= 6:
        return normalized_title
    return ""


def _dedupe_articles(articles):
    deduped = []
    seen = set()
    seen_title_keys = set()

    for article in articles or []:
        title = str(
            article.get("title_original")
            or article.get("title")
            or ""
        ).strip()
        url = str(article.get("url") or "").strip()
        normalized_title = _normalize_text(title)
        canonical_url = _canonical_article_url_for_dedupe(url)
        key = (normalized_title, canonical_url)
        title_key = _title_dedupe_key(title)
        if not key[0] and not key[1]:
            continue
        if key in seen or (title_key and title_key in seen_title_keys):
            continue
        seen.add(key)
        if title_key:
            seen_title_keys.add(title_key)
        deduped.append(article)

    return deduped


def _collect_english_hybrid_articles(
    query_list,
    source_profiles,
    article_counter=30,
    return_stats=False,
    recency_days_min=None,
    recency_days_max=None,
):
    """
    English hybrid mode:
    - RSS outlets are always used.
    - GNews/NewsAPI are included when present in selected high-factuality profiles.
    """
    _, translated_queries, _ = _prepare_queries_for_source_language(query_list, "en")

    rss_articles_result = _collect_english_rss_articles(
        translated_queries,
        source_profiles=source_profiles,
        article_counter=article_counter,
        return_stats=return_stats,
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max,
    )
    if return_stats:
        rss_articles, rss_stats = rss_articles_result
    else:
        rss_articles = rss_articles_result
        rss_stats = None
    rss_articles = _dedupe_articles(rss_articles)

    selected_sources = {
        _normalize_ascii((profile or {}).get("name", "")).strip().lower()
        for profile in (source_profiles or [])
    }
    include_news_apis = bool({"gnews api", "newsapi"} & selected_sources)

    if not include_news_apis:
        output = rss_articles[:article_counter]
        if return_stats:
            stats = rss_stats or _build_collector_stats(rss_articles, rss_articles, output)
            return output, stats
        return output

    api_result = _collect_english_articles(translated_queries, article_counter=article_counter, return_stats=return_stats)
    if return_stats:
        api_articles, api_stats = api_result
    else:
        api_articles = api_result
        api_stats = None
    api_articles = _dedupe_articles(api_articles)

    if not api_articles:
        output = rss_articles[:article_counter]
        if return_stats:
            stats = rss_stats or _build_collector_stats(rss_articles, rss_articles, output)
            return output, stats
        return output
    if not rss_articles:
        output = api_articles[:article_counter]
        if return_stats:
            stats = api_stats or _build_collector_stats(api_articles, api_articles, output)
            return output, stats
        return output

    # Keep RSS as primary, but reserve room so API sources are always represented.
    rss_quota = max(1, int(round(article_counter * 0.7)))
    api_quota = max(1, article_counter - rss_quota)

    merged = rss_articles[:rss_quota] + api_articles[:api_quota]
    merged = _dedupe_articles(
        merged + rss_articles[rss_quota:] + api_articles[api_quota:]
    )
    output = merged[:article_counter]
    if return_stats:
        combined_source_counts = {}
        for source_counts in [(rss_stats or {}).get("source_raw_counts", {}), (api_stats or {}).get("source_raw_counts", {})]:
            for key, value in source_counts.items():
                combined_source_counts[key] = int(combined_source_counts.get(key, 0)) + int(value)
        stats = {
            "raw_items_fetched": int((rss_stats or {}).get("raw_items_fetched", len(rss_articles))) + int((api_stats or {}).get("raw_items_fetched", len(api_articles))),
            "items_after_query_filter": int((rss_stats or {}).get("items_after_query_filter", len(rss_articles))) + int((api_stats or {}).get("items_after_query_filter", len(api_articles))),
            "items_after_output_cap": len(output),
            "source_raw_counts": combined_source_counts,
        }
        return output, stats
    return output


# Word characters plus Indic combining marks (vowel signs like ी, ो). Plain \w treats
# those as non-letters and shreds Hindi words into single characters.
_WORD_TOKEN_RE = r"(?:[^\W_]|[\u0900-\u097f])"


def _term_is_cjk(term):
    """True if the term contains Han, Kana or Hangul (scripts written without spaces)."""
    return any(
        "\u4e00" <= ch <= "\u9fff" or "\u3040" <= ch <= "\u30ff" or "\uac00" <= ch <= "\ud7af"
        for ch in str(term or "")
    )


def _term_is_cyrillic(term):
    term = str(term or "")
    return bool(term) and all("\u0400" <= ch <= "\u04ff" for ch in term)


def _term_matches(term, searchable_text, searchable_tokens):
    """
    Token match, allowing short word endings for longer terms, with two exceptions:
    - CJK has no word spaces, so match by substring.
    - Cyrillic is heavily inflected (экономика / экономики / экономический), so
      match on a stem that drops up to the last 3 letters.
    """
    if _term_is_cjk(term):
        return term in searchable_text
    if len(term) < 3:
        # Acronyms (ai, eu): whole word only, never inside "said" or "main".
        return re.search(rf"(?<![^\W_]){re.escape(term)}(?![^\W_])", searchable_text) is not None
    if _term_is_cyrillic(term) and len(term) >= 5:
        stem = term[: max(4, len(term) - 3)]
        return any(token.startswith(stem) for token in searchable_tokens)
    if term in searchable_tokens:
        return True
    if len(term) >= 5:
        # Plurals and short endings: midterm/midterms, élection/élections, Wahl/Wahlen.
        return any(
            (token.startswith(term) and len(token) - len(term) <= 3)
            or (len(token) >= 5 and term.startswith(token) and len(term) - len(token) <= 3)
            for token in searchable_tokens
        )
    return False


# Two-letter capitalized words that are ordinary English words or operators, not acronyms.
_NOT_ACRONYMS = {
    "OR", "AND", "NOT", "US", "IT", "IN", "ON", "AT", "TO", "DO", "NO", "SO", "BE", "WE",
    "HE", "ME", "MY", "BY", "OF", "AS", "IS", "AN", "UP", "IF", "GO", "OK", "AM", "OH",
}


def _query_acronyms(query):
    """Two-letter acronyms such as AI / IA / KI / EU / UN, which the 3-letter floor would drop."""
    return {
        token.lower() for token in re.findall(r"(?<![^\W_])[A-Z]{2}(?![^\W_])", str(query or ""))
        if token not in _NOT_ACRONYMS
    }


def _build_query_terms(query_list):
    terms = set()
    for query in query_list:
        terms.update(_query_acronyms(re.sub(r"(?<!\S)-\S+", " ", str(query or ""))))
        # Query expansions may contain boolean syntax and negations, e.g.
        # "(colombia OR colombian) AND (earthquake)" or "query -sports -movie".
        # Negated terms must not become positive match terms, and the boolean
        # operators themselves carry no relevance signal.
        cleaned = re.sub(r"(?<!\S)-\S+", " ", str(query or ""))
        cleaned = cleaned.replace("(", " ").replace(")", " ")
        normalized_query = _normalize_text(cleaned)
        if not normalized_query:
            continue
        for token in re.findall(_WORD_TOKEN_RE + "+", _fold_latin_accents(normalized_query), flags=re.UNICODE):
            # CJK words are often 2 characters; other scripts keep the 3-char floor.
            if len(token) < 3 and not (len(token) >= 2 and _term_is_cjk(token)):
                continue
            if token in GENERIC_QUERY_STOPWORDS:
                continue
            terms.add(token)
    if any(term in LATAM_INTENT_TERMS for term in terms):
        terms.update(LATAM_MATCH_TERMS)
    return terms


def _score_item_match(searchable_text, query_terms):
    if not query_terms:
        return 0, 0, 0
    searchable_text = _fold_latin_accents(searchable_text)
    searchable_tokens = set(re.findall(_WORD_TOKEN_RE + "{3,}", searchable_text, flags=re.UNICODE))
    matched = {term for term in query_terms if _term_matches(term, searchable_text, searchable_tokens)}
    base_score = len(matched)
    high_signal_score = sum(1 for term in matched if term not in HIGH_SIGNAL_GENERIC_TERMS)
    latam_score = sum(1 for term in LATAM_MATCH_TERMS if term in searchable_tokens)
    return base_score, high_signal_score, latam_score


def _adaptive_min_hits(query_terms):
    """
    Adaptive threshold to avoid over-pruning translated/non-English queries.
    """
    effective_terms = [term for term in (query_terms or []) if term and term not in HIGH_SIGNAL_GENERIC_TERMS]
    term_count = len(effective_terms)
    if term_count >= 10:
        return 3
    if term_count >= 5:
        return 2
    return 1


def _should_require_high_signal(query_terms):
    high_signal_terms = {t for t in (query_terms or set()) if t not in HIGH_SIGNAL_GENERIC_TERMS}
    return len(high_signal_terms) >= 6


def _filter_scored_items(scored_items, query_terms, requires_latam_match=False):
    if not scored_items:
        return []
    if not query_terms:
        return scored_items

    strict_min_hits = _adaptive_min_hits(query_terms)
    require_high_signal = _should_require_high_signal(query_terms)

    strict_items = [
        (item, score, hs, ls)
        for item, score, hs, ls in scored_items
        if score >= strict_min_hits
        and (not require_high_signal or hs >= 1)
        and (not requires_latam_match or ls >= 1)
    ]
    if strict_items:
        return strict_items

    relaxed_items = [
        (item, score, hs, ls)
        for item, score, hs, ls in scored_items
        if score >= 1
        and (not require_high_signal or hs >= 1)
        and (not requires_latam_match or ls >= 1)
    ]
    return relaxed_items


def _env_bool(name, default):
    value = str(os.getenv(name, str(default))).strip().lower()
    return value not in {"0", "false", "no", "off"}


def _env_int(name, default):
    raw = str(os.getenv(name, default)).strip()
    try:
        return int(raw)
    except (TypeError, ValueError):
        return int(default)


def _env_float(name, default):
    raw = str(os.getenv(name, default)).strip()
    try:
        return float(raw)
    except (TypeError, ValueError):
        return float(default)


def _build_pretranslation_gate_config(article_counter):
    keep_m = _env_int("PRETRANSLATION_PREFILTER_KEEP_M", -1)
    if keep_m <= 0:
        keep_m = max(1, int(article_counter or 30))
    keep_m = max(1, keep_m)
    if _env_bool("PRETRANSLATION_PREFILTER_RESPECT_ARTICLE_COUNTER", True):
        keep_m = min(keep_m, max(1, int(article_counter or keep_m)))

    min_keep_default = max(1, min(12, keep_m))
    min_keep = max(1, _env_int("PRETRANSLATION_PREFILTER_MIN_KEEP", min_keep_default))
    min_keep = min(min_keep, keep_m)
    exploration_pct = max(0.0, min(0.5, _env_float("PRETRANSLATION_PREFILTER_EXPLORATION_PCT", 0.15)))
    auto_widen = _env_bool("PRETRANSLATION_PREFILTER_AUTO_WIDEN", True)
    widen_factor = max(1.0, _env_float("PRETRANSLATION_PREFILTER_WIDEN_FACTOR", 1.6))
    return {
        "enabled": _env_bool("ENABLE_PRETRANSLATION_FILTER", True),
        "keep_m": keep_m,
        "min_keep": min_keep,
        "exploration_pct": exploration_pct,
        "auto_widen": auto_widen,
        "widen_factor": widen_factor,
    }


def _rank_scored_items(scored_items):
    ranked = list(scored_items or [])
    ranked.sort(
        key=lambda pair: (pair[3], pair[2], pair[1], pair[0].get("publishedAt", "")),
        reverse=True,
    )
    return ranked


def _content_hash_for_dedupe(item):
    text = _normalize_text(
        " ".join(
            [
                str((item or {}).get("title_original") or (item or {}).get("title") or ""),
                str((item or {}).get("description_original") or (item or {}).get("description") or ""),
                str((item or {}).get("publishedAt") or ""),
                str((item or {}).get("source") or ""),
            ]
        )
    )
    return hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest() if text else ""


def _dedupe_scored_items(scored_items):
    deduped = []
    seen = set()
    for item, score, hs, ls in scored_items or []:
        title = str(item.get("title_original") or item.get("title") or "").strip()
        url = str(item.get("url") or "").strip()
        key = (_normalize_text(title), url.lower())
        if not key[0] and not key[1]:
            continue
        if key in seen:
            continue
        seen.add(key)
        deduped.append((item, score, hs, ls))
    return deduped


def _deterministic_exploration_slice(remaining, count):
    if count <= 0 or not remaining:
        return []
    if count >= len(remaining):
        return list(remaining)

    selected = []
    seen_indexes = set()
    step = float(len(remaining)) / float(count)
    for i in range(count):
        idx = int(i * step)
        if idx >= len(remaining):
            idx = len(remaining) - 1
        if idx in seen_indexes:
            continue
        seen_indexes.add(idx)
        selected.append(remaining[idx])
    return selected


def _select_prefilter_candidates_for_translation(filtered_ranked_items, all_ranked_items, article_counter):
    gate_config = _build_pretranslation_gate_config(article_counter)
    gate_enabled = bool(gate_config.get("enabled", True))
    keep_m = max(1, int(gate_config.get("keep_m", max(1, int(article_counter or 30)))))

    base_pool = list(filtered_ranked_items or [])
    if not base_pool:
        base_pool = list(all_ranked_items or [])

    if not gate_enabled:
        selected = base_pool[:keep_m]
        return selected, {
            "enabled": False,
            "input_ranked_count": len(all_ranked_items or []),
            "filtered_ranked_count": len(filtered_ranked_items or []),
            "selected_for_translation": len(selected),
            "primary_keep_m": keep_m,
            "exploration_count": 0,
            "widened_once": False,
            "dropped_before_translation": max(0, len(all_ranked_items or []) - len(selected)),
        }

    primary_keep = base_pool[:keep_m]
    remaining = base_pool[keep_m:]
    exploration_count = int(round(keep_m * float(gate_config.get("exploration_pct", 0.0))))
    exploration_count = max(0, min(exploration_count, len(remaining)))
    exploration_slice = _deterministic_exploration_slice(remaining, exploration_count)

    selected = list(primary_keep) + list(exploration_slice)
    selected = _dedupe_scored_items(selected)

    widened_once = False
    min_keep = max(1, int(gate_config.get("min_keep", max(1, min(keep_m, 12)))))
    if bool(gate_config.get("auto_widen", True)) and len(selected) < min_keep:
        widened_once = True
        widen_factor = max(1.0, float(gate_config.get("widen_factor", 1.6)))
        widened_limit = int(round(keep_m * widen_factor))
        widened_limit = max(min_keep, widened_limit)
        widened_limit = min(len(base_pool), widened_limit)
        selected = _dedupe_scored_items(base_pool[:widened_limit])

    return selected, {
        "enabled": True,
        "input_ranked_count": len(all_ranked_items or []),
        "filtered_ranked_count": len(filtered_ranked_items or []),
        "selected_for_translation": len(selected),
        "primary_keep_m": keep_m,
        "exploration_count": len(exploration_slice),
        "widened_once": widened_once,
        "dropped_before_translation": max(0, len(all_ranked_items or []) - len(selected)),
    }


def _build_collector_stats(all_items, filtered_items, output_items):
    source_counts = Counter(str(item.get("source") or "") for item in (all_items or []))
    return {
        "raw_items_fetched": len(all_items or []),
        "items_after_query_filter": len(filtered_items or []),
        "items_after_output_cap": len(output_items or []),
        "source_raw_counts": dict(source_counts),
    }


def _merge_collector_stats(base_stats, runtime_stats):
    merged = dict(base_stats or {})
    merged_source_counts = dict((base_stats or {}).get("source_raw_counts", {}))

    for key, value in dict((runtime_stats or {}).get("source_raw_counts", {})).items():
        merged_source_counts[key] = int(merged_source_counts.get(key, 0)) + int(value)

    if merged_source_counts:
        merged["source_raw_counts"] = merged_source_counts
    if (runtime_stats or {}).get("source_errors"):
        merged["source_errors"] = list((runtime_stats or {}).get("source_errors", []))
    if (runtime_stats or {}).get("circuit_skips"):
        merged["circuit_skips"] = list((runtime_stats or {}).get("circuit_skips", []))
    return merged


def _feed_circuit_is_open(feed_url):
    state = FEED_CIRCUIT_STATE.get(feed_url)
    if not state:
        return False
    open_until = float(state.get("open_until_ts") or 0.0)
    if open_until <= time.time():
        return False
    return True


def _record_feed_failure(feed_url):
    now = time.time()
    state = FEED_CIRCUIT_STATE.get(feed_url, {"failures": 0, "open_until_ts": 0.0})
    failures = int(state.get("failures", 0)) + 1
    open_until = state.get("open_until_ts", 0.0)
    if failures >= FEED_CIRCUIT_BREAKER_THRESHOLD:
        open_until = now + FEED_CIRCUIT_BREAKER_COOLDOWN_SECS
    FEED_CIRCUIT_STATE[feed_url] = {
        "failures": failures,
        "open_until_ts": open_until,
        "last_failure_ts": now,
    }


def _record_feed_success(feed_url):
    FEED_CIRCUIT_STATE[feed_url] = {
        "failures": 0,
        "open_until_ts": 0.0,
        "last_failure_ts": 0.0,
    }


def _canonicalize_google_news_url(url_value):
    """
    Resolve Google News wrapper URLs to canonical publisher links for better exact-link fidelity.
    Only applied to Google News URLs.
    """
    url_text = str(url_value or "").strip()
    if not url_text:
        return ""
    if "news.google.com" not in url_text:
        return url_text
    if url_text in CANONICAL_URL_CACHE:
        return CANONICAL_URL_CACHE[url_text]

    final_url = url_text
    for method in ("head", "get"):
        try:
            request_fn = requests.head if method == "head" else requests.get
            response = request_fn(
                url_text,
                allow_redirects=True,
                timeout=6,
                headers={"User-Agent": "Mozilla/5.0 (compatible; NewsNerd/1.0)"},
                **({"stream": True} if method == "get" else {})
            )
            candidate = str(response.url or "").strip()
            if candidate and "news.google.com" not in candidate:
                final_url = candidate
                break
        except Exception:
            continue

    CANONICAL_URL_CACHE[url_text] = final_url
    return final_url


def _apply_source_diversity_cap(ranked_articles, article_counter):
    if not ranked_articles:
        return []
    source_cap = max(2, int(round(article_counter * SOURCE_DIVERSITY_CAP_RATIO)))
    selected = []
    by_source = {}
    for article in ranked_articles:
        source_name = str(article.get("source") or "").strip().lower() or "unknown"
        seen_count = by_source.get(source_name, 0)
        if seen_count >= source_cap:
            continue
        selected.append(article)
        by_source[source_name] = seen_count + 1
        if len(selected) >= article_counter:
            break

    if len(selected) < min(article_counter, len(ranked_articles)):
        already = set(id(article) for article in selected)
        for article in ranked_articles:
            if id(article) in already:
                continue
            selected.append(article)
            if len(selected) >= article_counter:
                break

    return selected


def _extract_rss_items(feed_text, source_name, source_language, source_factuality):
    items = []

    def _pick_thumbnail_from_element(element):
        if element is None:
            return ""
        candidate_xpaths = [
            ".//{http://search.yahoo.com/mrss/}thumbnail",
            ".//{http://search.yahoo.com/mrss/}content",
            ".//thumbnail",
            ".//image",
            ".//enclosure",
        ]
        for xpath in candidate_xpaths:
            for node in element.findall(xpath):
                if node is None:
                    continue
                for attr in ("url", "href", "src"):
                    candidate = str(node.attrib.get(attr) or "").strip()
                    if candidate:
                        return candidate
                text_candidate = str(node.text or "").strip()
                if text_candidate.startswith("http"):
                    return text_candidate
        for child_name in ("thumbnail", "image", "enclosure"):
            child = element.find(child_name)
            if child is not None:
                for attr in ("url", "href", "src"):
                    candidate = str(child.attrib.get(attr) or "").strip()
                    if candidate:
                        return candidate
        return ""

    def _clean_title_from_url(url_value):
        path = urlparse(str(url_value or "")).path
        slug = (path.rstrip("/").split("/")[-1] if path else "").strip()
        slug = re.sub(r"[_-]+", " ", unquote(slug))
        slug = re.sub(r"\s+", " ", slug).strip()
        return slug[:180] if slug else ""

    def _append_item(title, description, url, published_at, thumbnail_url="", resolved_source_url="", item_source=""):
        title = (title or "").strip()
        description = (description or "").strip()
        url = (url or "").strip()
        published_at = (published_at or "").strip()
        thumbnail_url = (thumbnail_url or "").strip()
        resolved_source_url = (resolved_source_url or "").strip()
        if published_at:
            try:
                published_at = parsedate_to_datetime(published_at).isoformat()
            except Exception:
                pass
        if not (title or description or url):
            return
        items.append(
            {
                "title_original": title,
                "description_original": html.unescape(re.sub(r"<[^>]+>", " ", description)).strip(),
                "url": url,
                "publishedAt": published_at,
                "source": item_source or source_name,
                "source_language": source_language,
                "source_factuality": source_factuality,
                "thumbnail_url": thumbnail_url,
                "image_url": thumbnail_url,
                "resolved_source_url": resolved_source_url or url,
            }
        )

    try:
        root = ET.fromstring(feed_text)
    except Exception:
        return items

    # RSS items
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        description = (item.findtext("description") or "").strip()
        url = (item.findtext("link") or "").strip()
        published_at = (item.findtext("pubDate") or "").strip()
        source_el = item.find("source")
        resolved_source_url = ""
        item_source = ""
        # Generic Google News searches name the real publisher per item; use it
        # so citations and trust badges show "Al Jazeera", not "Google News (en)".
        # Curated profiles keep their own name (e.g. a Reuters site: feed).
        if source_el is not None and str(source_name or "").startswith("Google News"):
            item_source = html.unescape(str(source_el.text or "")).strip()
        if source_el is not None:
            resolved_source_url = str(
                source_el.attrib.get("url")
                or source_el.attrib.get("href")
                or source_el.attrib.get("src")
                or source_el.text
                or ""
            ).strip()
        _append_item(
            title,
            description,
            url,
            published_at,
            _pick_thumbnail_from_element(item),
            resolved_source_url,
            item_source,
        )

    # Atom entries
    atom_entries = root.findall(".//{http://www.w3.org/2005/Atom}entry") or root.findall(".//entry")
    for entry in atom_entries:
        title = (entry.findtext("{http://www.w3.org/2005/Atom}title") or entry.findtext("title") or "").strip()
        description = (
            entry.findtext("{http://www.w3.org/2005/Atom}summary")
            or entry.findtext("summary")
            or entry.findtext("{http://www.w3.org/2005/Atom}content")
            or entry.findtext("content")
            or ""
        ).strip()
        link_el = entry.find("{http://www.w3.org/2005/Atom}link") or entry.find("link")
        url = ""
        if link_el is not None:
            url = (link_el.attrib.get("href") or (link_el.text or "")).strip()
        published_at = (
            entry.findtext("{http://www.w3.org/2005/Atom}published")
            or entry.findtext("published")
            or entry.findtext("{http://www.w3.org/2005/Atom}updated")
            or entry.findtext("updated")
            or ""
        ).strip()
        source_el = entry.find("source") or entry.find("{http://search.yahoo.com/mrss/}source")
        resolved_source_url = ""
        if source_el is not None:
            resolved_source_url = str(
                source_el.attrib.get("url")
                or source_el.attrib.get("href")
                or source_el.attrib.get("src")
                or source_el.text
                or ""
            ).strip()
        _append_item(
            title,
            description,
            url,
            published_at,
            _pick_thumbnail_from_element(entry),
            resolved_source_url,
        )

    # Sitemap/news-sitemap fallback
    ns_sm = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
    ns_news = "{http://www.google.com/schemas/sitemap-news/0.9}"
    sitemap_urls = root.findall(f".//{ns_sm}url") or root.findall(".//url")
    for entry in sitemap_urls:
        url = (
            entry.findtext(f"{ns_sm}loc")
            or entry.findtext("loc")
            or ""
        ).strip()
        title = (
            entry.findtext(f".//{ns_news}title")
            or entry.findtext(".//title")
            or _clean_title_from_url(url)
        ).strip()
        description = (
            entry.findtext(f".//{ns_news}keywords")
            or entry.findtext("news:keywords")
            or ""
        ).strip()
        published_at = (
            entry.findtext(f".//{ns_news}publication_date")
            or entry.findtext("lastmod")
            or ""
        ).strip()
        source_el = entry.find("source")
        resolved_source_url = ""
        if source_el is not None:
            resolved_source_url = str(
                source_el.attrib.get("url")
                or source_el.attrib.get("href")
                or source_el.attrib.get("src")
                or source_el.text
                or ""
            ).strip()
        _append_item(
            title,
            description,
            url,
            published_at,
            _pick_thumbnail_from_element(entry),
            resolved_source_url,
        )

    return items


def _extract_opml_feed_urls(opml_text):
    urls = []
    try:
        root = ET.fromstring(opml_text)
    except Exception:
        return urls

    root_tag = str(root.tag or "").lower()
    if "opml" not in root_tag:
        return urls

    for outline in root.findall(".//outline"):
        xml_url = (outline.attrib.get("xmlUrl") or outline.attrib.get("xmlurl") or "").strip()
        if xml_url:
            urls.append(xml_url)

    seen = set()
    unique_urls = []
    for url in urls:
        if url not in seen:
            unique_urls.append(url)
            seen.add(url)
    return unique_urls


def _collect_rss_items_from_urls(rss_urls, source_name, source_language, source_factuality, stats_bucket=None):
    all_items = []
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; NewsNerd/1.0; +http://127.0.0.1)",
        "Accept": "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
    }
    seen_urls = set()

    for rss_url in rss_urls:
        if rss_url in seen_urls:
            continue
        seen_urls.add(rss_url)
        if _feed_circuit_is_open(rss_url):
            if isinstance(stats_bucket, dict):
                stats_bucket.setdefault("circuit_skips", []).append(rss_url)
            continue
        fetch_error = None
        for attempt in range(2):
            try:
                response = requests.get(rss_url, headers=headers, timeout=20)
                response.raise_for_status()
                _record_feed_success(rss_url)
                # Some feeds intermittently break parser compatibility. Skip bad feeds safely.
                try:
                    items = _extract_rss_items(response.text, source_name, source_language, source_factuality)
                except Exception as parse_exc:
                    print(f"[RSS] Parse failed for {rss_url}. Skipping source. Error: {parse_exc}")
                    items = []
                if items:
                    all_items.extend(items)
                    if isinstance(stats_bucket, dict):
                        stats_bucket.setdefault("source_raw_counts", {})
                        stats_bucket["source_raw_counts"][source_name] = (
                            int(stats_bucket["source_raw_counts"].get(source_name, 0)) + len(items)
                        )
                    break

                # If this isn't a feed but an OPML feed directory, expand child feeds and retry.
                opml_urls = _extract_opml_feed_urls(response.text)
                for child_url in opml_urls:
                    if child_url in seen_urls:
                        continue
                    seen_urls.add(child_url)
                    try:
                        child_resp = requests.get(child_url, headers=headers, timeout=20)
                        child_resp.raise_for_status()
                        child_items = _extract_rss_items(
                            child_resp.text, source_name, source_language, source_factuality
                        )
                        if child_items:
                            all_items.extend(child_items)
                            if isinstance(stats_bucket, dict):
                                stats_bucket.setdefault("source_raw_counts", {})
                                stats_bucket["source_raw_counts"][source_name] = (
                                    int(stats_bucket["source_raw_counts"].get(source_name, 0)) + len(child_items)
                                )
                    except Exception as child_exc:
                        print(f"[RSS] Failed reading OPML child feed {child_url}: {child_exc}")
                break
            except Exception as exc:
                fetch_error = exc
                if attempt == 0:
                    time.sleep(0.6)
                    continue
        if fetch_error is not None:
            _record_feed_failure(rss_url)
            print(f"[RSS] Failed reading feed {rss_url}: {fetch_error}")
            if isinstance(stats_bucket, dict):
                stats_bucket.setdefault("source_errors", []).append(
                    {"source": source_name, "url": rss_url, "error": str(fetch_error)}
                )

    return all_items


def _append_recency_to_query(query, recency_days):
    query_text = str(query or "").strip()
    if not query_text:
        return ""
    if re.search(r"\bwhen:\d+d\b", query_text, flags=re.IGNORECASE):
        return query_text
    # Google News has no "when:0d"; a 0-day window ("Today") asks for the last
    # day and the local recency filter then keeps only the last 24 hours.
    days = max(1, _normalize_recency_days(recency_days))
    return f"{query_text} when:{days}d"


def _build_google_news_query_rss_url(query, source_language, recency_days=None):
    normalized_language = str(source_language or "").strip().lower()
    locale = GOOGLE_NEWS_LOCALE_BY_LANGUAGE.get(normalized_language)
    if not locale:
        return ""
    query = _append_recency_to_query(query, recency_days)
    if not query:
        return ""
    hl, gl, ceid = locale
    return (
        "https://news.google.com/rss/search?"
        f"q={quote_plus(query)}&hl={hl}&gl={gl}&ceid={ceid}"
    )


def _collect_query_language_fallback_items(queries, source_language, source_factuality, recency_days=None):
    fallback_urls = []
    seen = set()
    for query in queries or []:
        rss_url = _build_google_news_query_rss_url(query, source_language, recency_days=recency_days)
        if not rss_url or rss_url in seen:
            continue
        seen.add(rss_url)
        fallback_urls.append(rss_url)

    if not fallback_urls:
        return []

    fallback_source_name = f"Google News ({source_language})"
    return _collect_rss_items_from_urls(
        fallback_urls,
        source_name=fallback_source_name,
        source_language=source_language,
        source_factuality=source_factuality,
    )


def _prepare_queries_for_source_language(query_list, target_language):
    """
    For each user query, translate into the source language so each selected source
    language searches in its own language regardless of input language.
    """
    raw_queries = []
    translated_queries = []
    anchor_terms = []

    # OpenAI phrases queries the way local headlines do ("Midterms", not a
    # literal "élections intermédiaires"); Google stays the fallback.
    headline_style = {}
    target_is_english = str(target_language or "").strip().lower() in {"en", "english"}
    if not target_is_english and openai_translation.mode() != "google":
        pending = [str(q or "").strip() for q in query_list or [] if str(q or "").strip()]
        target_code = _normalize_google_translate_language_code(target_language)
        try:
            headline_style = dict(zip(pending, openai_translation.translate_queries(pending, "auto", target_code)))
        except Exception as exc:
            print(f"[Translate] OpenAI query translation failed: {exc}")

    for query in query_list or []:
        query = str(query or "").strip()
        if not query:
            continue
        raw_queries.append(query)
        if target_is_english:
            # Queries are already English; a round trip through Google only burns
            # rate limit (429s) and adds latency.
            translated = query
        elif headline_style.get(query):
            translated = headline_style[query]
        else:
            translated = translate_text_google(
                query,
                target_language=target_language,
                source_language="auto",
            )
        translated_queries.append((translated or query).strip())

        # Keep key named-entity terms (e.g., Starlink, NATO) as cross-language anchors.
        for token in re.findall(r"[^\W_]{3,}", query, flags=re.UNICODE):
            if token.lower() in GENERIC_QUERY_STOPWORDS:
                continue
            anchor_terms.append(token)

    # Gate relevance on the user's original query (and its translation), not
    # on LLM expansion variants: expansions add noisy positive terms (e.g.
    # 'sports', 'celebrity') that let irrelevant headlines pass the filter.
    gating_sources = []
    if raw_queries:
        gating_sources.append(raw_queries[0])
    if translated_queries:
        gating_sources.append(translated_queries[0])
    first_anchor_terms = []
    if raw_queries:
        # Use cleaned original terms so anchors cannot reintroduce exclusions.
        first_anchor_terms = list(_build_query_terms([raw_queries[0]]))
    query_terms = _build_query_terms(gating_sources + first_anchor_terms)
    return raw_queries, translated_queries, query_terms


def _article_text_for_query_match(article):
    title = (
        article.get("title_original")
        or article.get("title")
        or ""
    )
    description = (
        article.get("description_original")
        or article.get("description")
        or ""
    )
    return _normalize_text(f"{title} {description}")


def _has_query_overlap(articles, query_terms):
    if not articles:
        return False
    if not query_terms:
        return True
    for article in articles:
        searchable_text = _article_text_for_query_match(article)
        score, _hs, _ls = _score_item_match(searchable_text, query_terms)
        if score >= 1:
            return True
    return False


def _count_query_overlap(articles, query_terms):
    """Number of articles sharing at least one query term (all, if no terms)."""
    if not articles:
        return 0
    if not query_terms:
        return len(articles)
    # Recall is judged on real words: acronym-only hits ("KI-Aktien" for
    # "AI regulation") must not suppress the query-based fallback.
    query_terms = {t for t in query_terms if len(t) >= 3 or _term_is_cjk(t)} or query_terms
    count = 0
    for article in articles:
        score, _hs, _ls = _score_item_match(_article_text_for_query_match(article), query_terms)
        if score >= 1:
            count += 1
    return count


def _convert_query_fallback_items_to_articles(
    items,
    source_language_code,
    article_counter=30,
    query_terms=None,
    recency_days_min=None,
    recency_days_max=None,
):
    recency_filtered_items, recency_stats = _filter_articles_by_recency_window(
        items or [],
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max,
    )
    output = []
    selected_items = recency_filtered_items[: max(1, int(article_counter or 30))]
    if source_language_code != "en":
        prime_translations(
            [str(item.get("title_original") or "").strip() for item in selected_items]
            + [_trim_description_for_translation(item.get("description_original")) for item in selected_items],
            target_language="en",
            source_language=source_language_code,
        )
    for item in selected_items:
        title_original = str(item.get("title_original") or "").strip()
        description_original = str(item.get("description_original") or "").strip()
        url = str(item.get("url") or "").strip()
        if source_language_code == "en":
            title_en = title_original
            description_en = description_original
        else:
            title_en = translate_text_google(
                title_original,
                target_language="en",
                source_language=source_language_code,
            )
            description_en = translate_text_google(
                _trim_description_for_translation(description_original),
                target_language="en",
                source_language=source_language_code,
            )

        thumbnail_url = str(item.get("thumbnail_url") or item.get("image_url") or item.get("resolved_thumbnail_url") or "").strip()
        resolved_thumbnail_url = str(item.get("resolved_thumbnail_url") or thumbnail_url or "").strip()
        resolved_source_url = str(item.get("resolved_source_url") or url or "").strip()
        output.append(
            {
                "title": title_en or title_original,
                "title_original": title_original,
                "description": description_en or description_original,
                "description_original": description_original,
                "url": url,
                "publishedAt": item.get("publishedAt", ""),
                "source": item.get("source", f"Google News ({source_language_code})"),
                "source_language": source_language_code,
                "source_factuality": item.get("source_factuality", "unknown"),
                "thumbnail_url": thumbnail_url,
                "image_url": thumbnail_url,
                "resolved_thumbnail_url": resolved_thumbnail_url,
                "resolved_source_url": resolved_source_url,
                "fallback_used": True,
            }
        )
    return output, {"recency_window_filter": recency_stats}


def _collect_dataset_filtered_google_articles(
    query_list,
    source_profiles,
    source_language_code,
    normalized_factuality,
    recency_days_min,
    recency_days_max,
    article_counter,
):
    effective_recency_days = _normalize_recency_window(
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max,
    )[1]
    raw_queries, translated_queries, _query_terms = _prepare_queries_for_source_language(
        query_list, source_language_code
    )
    queries = translated_queries or raw_queries or list(query_list or [])
    fallback_factuality = (
        "high" if normalized_factuality == FACTUALITY_DEFAULT else normalized_factuality
    )
    google_items = _collect_query_language_fallback_items(
        queries,
        source_language=source_language_code,
        source_factuality=fallback_factuality,
        recency_days=effective_recency_days,
    )
    google_articles, pretranslation_gate_stats = _convert_query_fallback_items_to_articles(
        google_items,
        source_language_code,
        article_counter=article_counter,
        query_terms=_query_terms,
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max,
    )
    allowed_domains = _extract_allowed_domains_from_source_profiles(source_profiles)
    if not google_articles:
        return [], {
            "google_candidates_raw": 0,
            "google_candidates_after_dataset_filter": 0,
            "google_allowed_domains_count": len(allowed_domains),
            "recency_days": effective_recency_days,
            "recency_days_min": _normalize_recency_window(recency_days_min, recency_days_max)[0],
            "recency_days_max": effective_recency_days,
            "google_raw_sample": [],
            "google_after_dataset_filter_sample": [],
            "pretranslation_gate": pretranslation_gate_stats,
        }

    # Keep a bounded pool for ranking while preserving enough diversity.
    cap = max(article_counter * 6, 80)
    output = []
    dropped_by_domain_filter = 0
    for article in google_articles:
        url = str(article.get("url") or "").strip()
        if not url:
            continue
        if "news.google.com" in url:
            url = _canonicalize_google_news_url(url)
            article["url"] = url
        if not _is_article_domain_allowed(url, allowed_domains):
            dropped_by_domain_filter += 1
            continue
        domain = _extract_article_domain(url)
        if domain and str(article.get("source") or "").strip().lower().startswith("google news"):
            article["source"] = domain
        output.append(article)
        if len(output) >= cap:
            break

    output = _dedupe_articles(output)
    output, recency_stats = _filter_articles_by_recency_window(
        output,
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max,
    )
    return output, {
        "google_candidates_raw": len(google_articles),
        "google_candidates_after_dataset_filter": len(output),
        "google_domain_filter_dropped": dropped_by_domain_filter,
        "google_allowed_domains_count": len(allowed_domains),
        "recency_days": effective_recency_days,
        "recency_days_min": recency_stats.get("recency_days_min", _normalize_recency_window(recency_days_min, recency_days_max)[0]),
        "recency_days_max": recency_stats.get("recency_days_max", effective_recency_days),
        "google_raw_sample": [_article_log_view(item) for item in google_articles[:5]],
        "google_after_dataset_filter_sample": [_article_log_view(item) for item in output[:5]],
        "pretranslation_gate": pretranslation_gate_stats,
        "recency_window_filter": recency_stats,
    }


def _score_and_rank_articles(articles, query_terms):
    if not query_terms:
        ranked = list(articles or [])
        ranked.sort(key=lambda article: article.get("publishedAt", ""), reverse=True)
        return ranked

    scored = []
    for article in articles or []:
        searchable_text = _article_text_for_query_match(article)
        score, hs, ls = _score_item_match(searchable_text, query_terms)
        scored.append((article, score, hs, ls))

    strong = [entry for entry in scored if entry[1] >= 1]
    if strong:
        strong.sort(
            key=lambda pair: (pair[2], pair[1], pair[0].get("publishedAt", "")),
            reverse=True
        )
        return [article for article, _score, _hs, _ls in strong]

    fallback_rank = [entry for entry in scored]
    fallback_rank.sort(
        key=lambda pair: (pair[2], pair[1], pair[0].get("publishedAt", "")),
        reverse=True
    )
    return [article for article, _score, _hs, _ls in fallback_rank]


def _ensure_query_recall_articles(
    articles,
    query_list,
    normalized_source,
    normalized_factuality,
    article_counter,
    recency_days=DEFAULT_QUERY_RECENCY_DAYS,
    recency_days_min=None,
    recency_days_max=None,
    allowed_domains=None,
    return_stats=False,
):
    source_language_code = SOURCE_TO_LANGUAGE_CODE.get(normalized_source, "en")
    normalized_recency_min_days, normalized_recency_max_days = _normalize_recency_window(
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max if recency_days_max is not None else recency_days,
    )
    raw_queries, translated_queries, query_terms = _prepare_queries_for_source_language(
        query_list, source_language_code
    )
    diagnostics = {
        "selected_source_language": normalized_source,
        "source_language_code": source_language_code,
        "translated_queries": translated_queries,
        "query_terms": sorted(query_terms),
        "curated_candidates": 0,
        "curated_match_count": 0,
        "curated_match_ratio": 0.0,
        "fallback_used": False,
        "fallback_count": 0,
        "fallback_reason": "",
        "strict_curated_mode": STRICT_CURATED_MODE,
        "recency_days": normalized_recency_max_days,
        "recency_days_min": normalized_recency_min_days,
        "recency_days_max": normalized_recency_max_days,
    }

    deduped_articles = _dedupe_articles(articles or [])
    deduped_articles, recency_stats = _filter_articles_by_recency_window(
        deduped_articles,
        recency_days_min=normalized_recency_min_days,
        recency_days_max=normalized_recency_max_days,
    )
    diagnostics["curated_candidates"] = len(deduped_articles)
    diagnostics["recency_filter"] = recency_stats
    # One stray headline sharing a single word must not count as good recall:
    # require a few matches, otherwise fall through to the query-based fallback
    # (which is merged with the curated candidates below).
    min_curated_matches = max(1, _env_int("NEWSNERD_MIN_CURATED_MATCHES", 3))
    if deduped_articles and _count_query_overlap(deduped_articles, query_terms) >= min_curated_matches:
        curated_match_count = len(deduped_articles)
        diagnostics["curated_match_count"] = curated_match_count
        diagnostics["curated_match_ratio"] = 1.0
        ranked_articles = _score_and_rank_articles(deduped_articles, query_terms)
        for article in ranked_articles:
            article["url"] = _canonicalize_google_news_url(article.get("url", ""))
        result = ranked_articles[:article_counter]
        if return_stats:
            return result, diagnostics
        return result

    diagnostics["fallback_used"] = True
    diagnostics["fallback_reason"] = "no_curated_candidates" if not deduped_articles else "low_curated_recall"
    fallback_factuality = (
        "high" if normalized_factuality == FACTUALITY_DEFAULT else normalized_factuality
    )
    fallback_items = _collect_query_language_fallback_items(
        translated_queries or raw_queries or query_list,
        source_language=source_language_code,
        source_factuality=fallback_factuality,
        recency_days=normalized_recency_max_days,
    )
    fallback_articles, _fallback_gate_stats = _convert_query_fallback_items_to_articles(
        fallback_items,
        source_language_code,
        article_counter=article_counter,
        query_terms=query_terms,
        recency_days_min=normalized_recency_min_days,
        recency_days_max=normalized_recency_max_days,
    )
    fallback_articles, fallback_recency_stats = _filter_articles_by_recency_window(
        fallback_articles,
        recency_days_min=normalized_recency_min_days,
        recency_days_max=normalized_recency_max_days,
    )
    if allowed_domains:
        constrained_fallback = []
        for article in fallback_articles:
            url = str(article.get("url") or "").strip()
            if not url:
                continue
            if "news.google.com" in url:
                url = _canonicalize_google_news_url(url)
                article["url"] = url
            domain_check_url = url
            if "news.google.com" in url:
                # Google's encoded redirect can't be decoded offline; judge the
                # publisher by the domain the RSS item declared for it.
                domain_check_url = str(article.get("resolved_source_url") or "").strip() or url
            if not _is_article_domain_allowed(domain_check_url, allowed_domains):
                continue
            constrained_fallback.append(article)
        fallback_articles = constrained_fallback
    diagnostics["fallback_count"] = len(fallback_articles)
    diagnostics["curated_match_count"] = 0
    diagnostics["curated_match_ratio"] = 0.0

    merged_articles = _dedupe_articles(deduped_articles + fallback_articles)
    ranked_articles = _score_and_rank_articles(merged_articles, query_terms)
    for article in ranked_articles:
        article["url"] = _canonicalize_google_news_url(article.get("url", ""))
    result = ranked_articles[:article_counter]
    if return_stats:
        return result, diagnostics
    return result


def _collect_translated_rss_articles(
    query_list,
    source_profiles,
    article_counter=30,
    source_language_code="en",
    source_label="Language",
    return_stats=False,
    requires_latam_intent=False,
    recency_days_min=None,
    recency_days_max=None,
):
    raw_queries, translated_queries, query_terms = _prepare_queries_for_source_language(
        query_list, source_language_code
    )

    collector_runtime_stats = {"source_errors": [], "circuit_skips": [], "source_raw_counts": {}}
    all_items = []
    for profile in source_profiles:
        all_items.extend(
            _collect_rss_items_from_urls(
                profile["urls"],
                source_name=profile["name"],
                source_language=source_language_code,
                source_factuality=profile["factuality"],
                stats_bucket=collector_runtime_stats,
            )
        )

    if not all_items:
        if return_stats:
            return [], _merge_collector_stats(
                _build_collector_stats([], [], []),
                collector_runtime_stats,
            )
        return []

    scored_items = []
    requires_latam_match = False
    if requires_latam_intent:
        requires_latam_match = any(term in LATAM_INTENT_TERMS for term in query_terms)
    for item in all_items:
        searchable_text = _normalize_text(
            f"{item.get('title_original', '')} {item.get('description_original', '')}"
        )
        match_score, high_signal_score, latam_score = _score_item_match(searchable_text, query_terms)
        scored_items.append((item, match_score, high_signal_score, latam_score))

    filtered_items = (
        _filter_scored_items(scored_items, query_terms, requires_latam_match=requires_latam_match)
        if query_terms
        else scored_items
    )
    if not filtered_items:
        if query_terms:
            if return_stats:
                return [], _build_collector_stats(all_items, [], [])
            return []
        filtered_items = [(item, 0, 0, 0) for item in all_items]

    filtered_items, recency_stats = _filter_scored_items_by_recency_window(
        filtered_items,
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max,
    )
    if not filtered_items:
        if return_stats:
            stats = _merge_collector_stats(
                _build_collector_stats(all_items, [], []),
                collector_runtime_stats,
            )
            stats["pretranslation_recency_filter"] = recency_stats
            return [], stats
        return []

    filtered_items.sort(
        key=lambda pair: (pair[2], pair[1], pair[0].get("publishedAt", "")),
        reverse=True
    )

    if source_language_code != "en":
        # The loop below keeps the first article_counter unique items; translate those in one batch.
        to_prime, prime_keys = [], set()
        for item, _score, _hs, _ls in filtered_items:
            key = (item.get("title_original", ""), item.get("url", ""))
            if key in prime_keys:
                continue
            prime_keys.add(key)
            to_prime.append(item)
            if len(to_prime) >= article_counter:
                break
        prime_translations(
            [item.get("title_original", "") for item in to_prime]
            + [_trim_description_for_translation(item.get("description_original", "")) for item in to_prime],
            target_language="en",
            source_language=source_language_code,
        )

    seen_keys = set()
    output = []
    for item, _score, _hs, _ls in filtered_items:
        dedup_key = (item.get("title_original", ""), item.get("url", ""))
        if dedup_key in seen_keys:
            continue
        title_original = item.get("title_original", "")
        description_original = item.get("description_original", "")

        if source_language_code == "en":
            title_en = title_original
            description_en = description_original
        else:
            title_en = translate_text_google(
                title_original, target_language="en", source_language=source_language_code
            )
            description_en = translate_text_google(
                _trim_description_for_translation(description_original),
                target_language="en",
                source_language=source_language_code,
            )

        thumbnail_url = str(item.get("thumbnail_url") or item.get("image_url") or item.get("resolved_thumbnail_url") or "").strip()
        resolved_thumbnail_url = str(item.get("resolved_thumbnail_url") or thumbnail_url or "").strip()
        resolved_source_url = str(item.get("resolved_source_url") or item.get("url") or "").strip()
        output.append(
            {
                "title": title_en or title_original,
                "title_original": title_original,
                "description": description_en or description_original,
                "description_original": description_original,
                "url": item.get("url", ""),
                "publishedAt": item.get("publishedAt", ""),
                "source": item.get("source", f"{source_label} RSS"),
                "source_language": source_language_code,
                "source_factuality": item.get("source_factuality", "unknown"),
                "thumbnail_url": thumbnail_url,
                "image_url": thumbnail_url,
                "resolved_thumbnail_url": resolved_thumbnail_url,
                "resolved_source_url": resolved_source_url,
            }
        )
        seen_keys.add(dedup_key)
        if len(output) >= article_counter:
            break

    stats = _merge_collector_stats(
        _build_collector_stats(all_items, filtered_items, output),
        collector_runtime_stats,
    )
    stats["pretranslation_recency_filter"] = recency_stats
    if return_stats:
        return output, stats
    return output


def _collect_spanish_articles(
    query_list,
    source_profiles,
    article_counter=30,
    return_stats=False,
    recency_days_min=None,
    recency_days_max=None,
):
    """
    Spanish mode:
    Pull from selected Spanish RSS sources and translate content fields to English
    for downstream processing.
    """
    return _collect_translated_rss_articles(
        query_list=query_list,
        source_profiles=source_profiles,
        article_counter=article_counter,
        source_language_code="es",
        source_label="Spanish",
        return_stats=return_stats,
        requires_latam_intent=True,
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max,
    )

    collector_runtime_stats = {"source_errors": [], "circuit_skips": [], "source_raw_counts": {}}
    all_items = []
    for profile in source_profiles:
        all_items.extend(
            _collect_rss_items_from_urls(
                profile["urls"],
                source_name=profile["name"],
                source_language="es",
                source_factuality=profile["factuality"],
                stats_bucket=collector_runtime_stats,
            )
        )

    if not all_items:
        if return_stats:
            return [], _merge_collector_stats(
                _build_collector_stats([], [], []),
                collector_runtime_stats,
            )
        return []

    scored_items = []
    requires_latam_match = any(term in LATAM_INTENT_TERMS for term in query_terms)
    for item in all_items:
        searchable_text = _normalize_text(
            f"{item.get('title_original', '')} {item.get('description_original', '')}"
        )
        match_score, high_signal_score, latam_score = _score_item_match(searchable_text, query_terms)
        scored_items.append((item, match_score, high_signal_score, latam_score))

    filtered_items = (
        _filter_scored_items(scored_items, query_terms, requires_latam_match=requires_latam_match)
        if query_terms else scored_items
    )

    if not filtered_items:
        if query_terms:
            if return_stats:
                return [], _build_collector_stats(all_items, [], [])
            return []
        filtered_items = [(item, 0, 0, 0) for item in all_items]

    filtered_items.sort(
        key=lambda pair: (pair[3], pair[2], pair[1], pair[0].get("publishedAt", "")),
        reverse=True
    )

    seen_keys = set()
    output = []
    for item, _score, _hs, _ls in filtered_items:
        dedup_key = (item.get("title_original", ""), item.get("url", ""))
        if dedup_key in seen_keys:
            continue

        title_original = item.get("title_original", "")
        description_original = item.get("description_original", "")

        title_en = translate_text_google(
            title_original, target_language="en", source_language="es"
        )
        description_en = translate_text_google(
            description_original, target_language="en", source_language="es"
        )

        output.append(
            {
                "title": title_en or title_original,
                "title_original": title_original,
                "description": description_en or description_original,
                "description_original": description_original,
                "url": item.get("url", ""),
                "publishedAt": item.get("publishedAt", ""),
                "source": item.get("source", "Spanish RSS"),
                "source_language": "es",
                "source_factuality": item.get("source_factuality", "unknown"),
            }
        )
        seen_keys.add(dedup_key)

        if len(output) >= article_counter:
            break

    stats = _merge_collector_stats(
        _build_collector_stats(all_items, filtered_items, output),
        collector_runtime_stats,
    )
    if return_stats:
        return output, stats
    return output


def _collect_french_articles(
    query_list,
    source_profiles,
    article_counter=30,
    return_stats=False,
    recency_days_min=None,
    recency_days_max=None,
):
    """
    French mode:
    Pull from selected French RSS sources and translate content fields to English
    for downstream synthesis/relevance.
    """
    return _collect_translated_rss_articles(
        query_list=query_list,
        source_profiles=source_profiles,
        article_counter=article_counter,
        source_language_code="fr",
        source_label="French",
        return_stats=return_stats,
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max,
    )

    collector_runtime_stats = {"source_errors": [], "circuit_skips": [], "source_raw_counts": {}}
    all_items = []
    for profile in source_profiles:
        all_items.extend(
            _collect_rss_items_from_urls(
                profile["urls"],
                source_name=profile["name"],
                source_language="fr",
                source_factuality=profile["factuality"],
                stats_bucket=collector_runtime_stats,
            )
        )

    if not all_items:
        if return_stats:
            return [], _merge_collector_stats(
                _build_collector_stats([], [], []),
                collector_runtime_stats,
            )
        return []

    scored_items = []
    for item in all_items:
        searchable_text = _normalize_text(
            f"{item.get('title_original', '')} {item.get('description_original', '')}"
        )
        match_score, high_signal_score, latam_score = _score_item_match(searchable_text, query_terms)
        scored_items.append((item, match_score, high_signal_score, latam_score))

    filtered_items = _filter_scored_items(scored_items, query_terms) if query_terms else scored_items

    if not filtered_items:
        if query_terms:
            if return_stats:
                return [], _build_collector_stats(all_items, [], [])
            return []
        filtered_items = [(item, 0, 0, 0) for item in all_items]

    filtered_items.sort(
        key=lambda pair: (pair[2], pair[1], pair[0].get("publishedAt", "")),
        reverse=True
    )

    seen_keys = set()
    output = []
    for item, _score, _hs, _ls in filtered_items:
        dedup_key = (item.get("title_original", ""), item.get("url", ""))
        if dedup_key in seen_keys:
            continue

        title_original = item.get("title_original", "")
        description_original = item.get("description_original", "")

        title_en = translate_text_google(
            title_original, target_language="en", source_language="fr"
        )
        description_en = translate_text_google(
            description_original, target_language="en", source_language="fr"
        )

        output.append(
            {
                "title": title_en or title_original,
                "title_original": title_original,
                "description": description_en or description_original,
                "description_original": description_original,
                "url": item.get("url", ""),
                "publishedAt": item.get("publishedAt", ""),
                "source": item.get("source", "French RSS"),
                "source_language": "fr",
                "source_factuality": item.get("source_factuality", "unknown"),
            }
        )
        seen_keys.add(dedup_key)

        if len(output) >= article_counter:
            break

    stats = _merge_collector_stats(
        _build_collector_stats(all_items, filtered_items, output),
        collector_runtime_stats,
    )
    if return_stats:
        return output, stats
    return output


def _collect_german_articles(
    query_list,
    source_profiles,
    article_counter=30,
    return_stats=False,
    recency_days_min=None,
    recency_days_max=None,
):
    """
    German mode:
    Pull from selected German RSS sources and translate content fields to English
    for downstream synthesis/relevance.
    """
    return _collect_translated_rss_articles(
        query_list=query_list,
        source_profiles=source_profiles,
        article_counter=article_counter,
        source_language_code="de",
        source_label="German",
        return_stats=return_stats,
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max,
    )

    collector_runtime_stats = {"source_errors": [], "circuit_skips": [], "source_raw_counts": {}}
    all_items = []
    for profile in source_profiles:
        all_items.extend(
            _collect_rss_items_from_urls(
                profile["urls"],
                source_name=profile["name"],
                source_language="de",
                source_factuality=profile["factuality"],
                stats_bucket=collector_runtime_stats,
            )
        )

    if not all_items:
        if return_stats:
            return [], _merge_collector_stats(
                _build_collector_stats([], [], []),
                collector_runtime_stats,
            )
        return []

    scored_items = []
    for item in all_items:
        searchable_text = _normalize_text(
            f"{item.get('title_original', '')} {item.get('description_original', '')}"
        )
        match_score, high_signal_score, latam_score = _score_item_match(searchable_text, query_terms)
        scored_items.append((item, match_score, high_signal_score, latam_score))

    filtered_items = _filter_scored_items(scored_items, query_terms) if query_terms else scored_items

    if not filtered_items:
        if query_terms:
            if return_stats:
                return [], _build_collector_stats(all_items, [], [])
            return []
        filtered_items = [(item, 0, 0, 0) for item in all_items]

    filtered_items.sort(
        key=lambda pair: (pair[2], pair[1], pair[0].get("publishedAt", "")),
        reverse=True
    )

    seen_keys = set()
    output = []
    for item, _score, _hs, _ls in filtered_items:
        dedup_key = (item.get("title_original", ""), item.get("url", ""))
        if dedup_key in seen_keys:
            continue

        title_original = item.get("title_original", "")
        description_original = item.get("description_original", "")

        title_en = translate_text_google(
            title_original, target_language="en", source_language="de"
        )
        description_en = translate_text_google(
            description_original, target_language="en", source_language="de"
        )

        output.append(
            {
                "title": title_en or title_original,
                "title_original": title_original,
                "description": description_en or description_original,
                "description_original": description_original,
                "url": item.get("url", ""),
                "publishedAt": item.get("publishedAt", ""),
                "source": item.get("source", "German RSS"),
                "source_language": "de",
                "source_factuality": item.get("source_factuality", "unknown"),
            }
        )
        seen_keys.add(dedup_key)

        if len(output) >= article_counter:
            break

    stats = _merge_collector_stats(
        _build_collector_stats(all_items, filtered_items, output),
        collector_runtime_stats,
    )
    if return_stats:
        return output, stats
    return output


def _collect_dutch_articles(
    query_list,
    source_profiles,
    article_counter=30,
    return_stats=False,
    recency_days_min=None,
    recency_days_max=None,
):
    """
    Dutch mode:
    Pull from selected Dutch RSS sources and translate content fields to English
    for downstream synthesis/relevance.
    """
    return _collect_translated_rss_articles(
        query_list=query_list,
        source_profiles=source_profiles,
        article_counter=article_counter,
        source_language_code="nl",
        source_label="Dutch",
        return_stats=return_stats,
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max,
    )

    collector_runtime_stats = {"source_errors": [], "circuit_skips": [], "source_raw_counts": {}}
    all_items = []
    for profile in source_profiles:
        all_items.extend(
            _collect_rss_items_from_urls(
                profile["urls"],
                source_name=profile["name"],
                source_language="nl",
                source_factuality=profile["factuality"],
                stats_bucket=collector_runtime_stats,
            )
        )

    if not all_items:
        if return_stats:
            return [], _merge_collector_stats(
                _build_collector_stats([], [], []),
                collector_runtime_stats,
            )
        return []

    scored_items = []
    for item in all_items:
        searchable_text = _normalize_text(
            f"{item.get('title_original', '')} {item.get('description_original', '')}"
        )
        match_score, high_signal_score, latam_score = _score_item_match(searchable_text, query_terms)
        scored_items.append((item, match_score, high_signal_score, latam_score))

    filtered_items = _filter_scored_items(scored_items, query_terms) if query_terms else scored_items

    if not filtered_items:
        if query_terms:
            if return_stats:
                return [], _build_collector_stats(all_items, [], [])
            return []
        filtered_items = [(item, 0, 0, 0) for item in all_items]

    filtered_items.sort(
        key=lambda pair: (pair[2], pair[1], pair[0].get("publishedAt", "")),
        reverse=True
    )

    seen_keys = set()
    output = []
    for item, _score, _hs, _ls in filtered_items:
        dedup_key = (item.get("title_original", ""), item.get("url", ""))
        if dedup_key in seen_keys:
            continue

        title_original = item.get("title_original", "")
        description_original = item.get("description_original", "")

        title_en = translate_text_google(
            title_original, target_language="en", source_language="nl"
        )
        description_en = translate_text_google(
            description_original, target_language="en", source_language="nl"
        )

        output.append(
            {
                "title": title_en or title_original,
                "title_original": title_original,
                "description": description_en or description_original,
                "description_original": description_original,
                "url": item.get("url", ""),
                "publishedAt": item.get("publishedAt", ""),
                "source": item.get("source", "Dutch RSS"),
                "source_language": "nl",
                "source_factuality": item.get("source_factuality", "unknown"),
            }
        )
        seen_keys.add(dedup_key)

        if len(output) >= article_counter:
            break

    stats = _merge_collector_stats(
        _build_collector_stats(all_items, filtered_items, output),
        collector_runtime_stats,
    )
    if return_stats:
        return output, stats
    return output


def _collect_portuguese_articles(
    query_list,
    source_profiles,
    article_counter=30,
    return_stats=False,
    recency_days_min=None,
    recency_days_max=None,
):
    """
    Portuguese mode:
    Pull from selected Portuguese RSS sources and translate content fields to English
    for downstream synthesis/relevance.
    """
    return _collect_translated_rss_articles(
        query_list=query_list,
        source_profiles=source_profiles,
        article_counter=article_counter,
        source_language_code="pt",
        source_label="Portuguese",
        return_stats=return_stats,
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max,
    )

    collector_runtime_stats = {"source_errors": [], "circuit_skips": [], "source_raw_counts": {}}
    all_items = []
    for profile in source_profiles:
        all_items.extend(
            _collect_rss_items_from_urls(
                profile["urls"],
                source_name=profile["name"],
                source_language="pt",
                source_factuality=profile["factuality"],
                stats_bucket=collector_runtime_stats,
            )
        )

    if not all_items:
        if return_stats:
            return [], _merge_collector_stats(
                _build_collector_stats([], [], []),
                collector_runtime_stats,
            )
        return []

    scored_items = []
    for item in all_items:
        searchable_text = _normalize_text(
            f"{item.get('title_original', '')} {item.get('description_original', '')}"
        )
        match_score, high_signal_score, latam_score = _score_item_match(searchable_text, query_terms)
        scored_items.append((item, match_score, high_signal_score, latam_score))

    filtered_items = _filter_scored_items(scored_items, query_terms) if query_terms else scored_items

    if not filtered_items:
        if query_terms:
            if return_stats:
                return [], _build_collector_stats(all_items, [], [])
            return []
        filtered_items = [(item, 0, 0, 0) for item in all_items]

    filtered_items.sort(
        key=lambda pair: (pair[2], pair[1], pair[0].get("publishedAt", "")),
        reverse=True
    )

    seen_keys = set()
    output = []
    for item, _score, _hs, _ls in filtered_items:
        dedup_key = (item.get("title_original", ""), item.get("url", ""))
        if dedup_key in seen_keys:
            continue

        title_original = item.get("title_original", "")
        description_original = item.get("description_original", "")

        title_en = translate_text_google(
            title_original, target_language="en", source_language="pt"
        )
        description_en = translate_text_google(
            description_original, target_language="en", source_language="pt"
        )

        output.append(
            {
                "title": title_en or title_original,
                "title_original": title_original,
                "description": description_en or description_original,
                "description_original": description_original,
                "url": item.get("url", ""),
                "publishedAt": item.get("publishedAt", ""),
                "source": item.get("source", "Portuguese RSS"),
                "source_language": "pt",
                "source_factuality": item.get("source_factuality", "unknown"),
            }
        )
        seen_keys.add(dedup_key)

        if len(output) >= article_counter:
            break

    stats = _merge_collector_stats(
        _build_collector_stats(all_items, filtered_items, output),
        collector_runtime_stats,
    )
    if return_stats:
        return output, stats
    return output


def _collect_ukrainian_articles(
    query_list,
    source_profiles,
    article_counter=30,
    return_stats=False,
    recency_days_min=None,
    recency_days_max=None,
):
    """
    Ukrainian mode:
    Pull from selected Ukrainian RSS sources and translate content fields to English
    for downstream synthesis/relevance.
    """
    return _collect_translated_rss_articles(
        query_list=query_list,
        source_profiles=source_profiles,
        article_counter=article_counter,
        source_language_code="uk",
        source_label="Ukrainian",
        return_stats=return_stats,
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max,
    )

    collector_runtime_stats = {"source_errors": [], "circuit_skips": [], "source_raw_counts": {}}
    all_items = []
    for profile in source_profiles:
        all_items.extend(
            _collect_rss_items_from_urls(
                profile["urls"],
                source_name=profile["name"],
                source_language="uk",
                source_factuality=profile["factuality"],
                stats_bucket=collector_runtime_stats,
            )
        )

    if not all_items:
        if return_stats:
            return [], _merge_collector_stats(
                _build_collector_stats([], [], []),
                collector_runtime_stats,
            )
        return []

    scored_items = []
    for item in all_items:
        searchable_text = _normalize_text(
            f"{item.get('title_original', '')} {item.get('description_original', '')}"
        )
        match_score, high_signal_score, latam_score = _score_item_match(searchable_text, query_terms)
        scored_items.append((item, match_score, high_signal_score, latam_score))

    filtered_items = _filter_scored_items(scored_items, query_terms) if query_terms else scored_items

    if not filtered_items:
        if query_terms:
            if return_stats:
                return [], _build_collector_stats(all_items, [], [])
            return []
        filtered_items = [(item, 0, 0, 0) for item in all_items]

    filtered_items.sort(
        key=lambda pair: (pair[2], pair[1], pair[0].get("publishedAt", "")),
        reverse=True
    )

    seen_keys = set()
    output = []
    for item, _score, _hs, _ls in filtered_items:
        dedup_key = (item.get("title_original", ""), item.get("url", ""))
        if dedup_key in seen_keys:
            continue

        title_original = item.get("title_original", "")
        description_original = item.get("description_original", "")

        title_en = translate_text_google(
            title_original, target_language="en", source_language="uk"
        )
        description_en = translate_text_google(
            description_original, target_language="en", source_language="uk"
        )

        output.append(
            {
                "title": title_en or title_original,
                "title_original": title_original,
                "description": description_en or description_original,
                "description_original": description_original,
                "url": item.get("url", ""),
                "publishedAt": item.get("publishedAt", ""),
                "source": item.get("source", "Ukrainian RSS"),
                "source_language": "uk",
                "source_factuality": item.get("source_factuality", "unknown"),
            }
        )
        seen_keys.add(dedup_key)

        if len(output) >= article_counter:
            break

    stats = _merge_collector_stats(
        _build_collector_stats(all_items, filtered_items, output),
        collector_runtime_stats,
    )
    if return_stats:
        return output, stats
    return output


def _collect_russian_articles(
    query_list,
    source_profiles,
    article_counter=30,
    return_stats=False,
    recency_days_min=None,
    recency_days_max=None,
):
    """
    Russian mode:
    Pull from selected Russian RSS sources and translate content fields to English
    for downstream synthesis/relevance.
    """
    return _collect_translated_rss_articles(
        query_list=query_list,
        source_profiles=source_profiles,
        article_counter=article_counter,
        source_language_code="ru",
        source_label="Russian",
        return_stats=return_stats,
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max,
    )

    collector_runtime_stats = {"source_errors": [], "circuit_skips": [], "source_raw_counts": {}}
    all_items = []
    for profile in source_profiles:
        all_items.extend(
            _collect_rss_items_from_urls(
                profile["urls"],
                source_name=profile["name"],
                source_language="ru",
                source_factuality=profile["factuality"],
                stats_bucket=collector_runtime_stats,
            )
        )

    if not all_items:
        if return_stats:
            return [], _merge_collector_stats(
                _build_collector_stats([], [], []),
                collector_runtime_stats,
            )
        return []

    scored_items = []
    for item in all_items:
        searchable_text = _normalize_text(
            f"{item.get('title_original', '')} {item.get('description_original', '')}"
        )
        match_score, high_signal_score, latam_score = _score_item_match(searchable_text, query_terms)
        scored_items.append((item, match_score, high_signal_score, latam_score))

    filtered_items = _filter_scored_items(scored_items, query_terms) if query_terms else scored_items

    if not filtered_items:
        if query_terms:
            if return_stats:
                return [], _build_collector_stats(all_items, [], [])
            return []
        filtered_items = [(item, 0, 0, 0) for item in all_items]

    filtered_items.sort(
        key=lambda pair: (pair[2], pair[1], pair[0].get("publishedAt", "")),
        reverse=True
    )

    seen_keys = set()
    output = []
    for item, _score, _hs, _ls in filtered_items:
        dedup_key = (item.get("title_original", ""), item.get("url", ""))
        if dedup_key in seen_keys:
            continue

        title_original = item.get("title_original", "")
        description_original = item.get("description_original", "")

        title_en = translate_text_google(
            title_original, target_language="en", source_language="ru"
        )
        description_en = translate_text_google(
            description_original, target_language="en", source_language="ru"
        )

        output.append(
            {
                "title": title_en or title_original,
                "title_original": title_original,
                "description": description_en or description_original,
                "description_original": description_original,
                "url": item.get("url", ""),
                "publishedAt": item.get("publishedAt", ""),
                "source": item.get("source", "Russian RSS"),
                "source_language": "ru",
                "source_factuality": item.get("source_factuality", "unknown"),
            }
        )
        seen_keys.add(dedup_key)

        if len(output) >= article_counter:
            break

    stats = _merge_collector_stats(
        _build_collector_stats(all_items, filtered_items, output),
        collector_runtime_stats,
    )
    if return_stats:
        return output, stats
    return output


def _collect_romanian_articles(
    query_list,
    source_profiles,
    article_counter=30,
    return_stats=False,
    recency_days_min=None,
    recency_days_max=None,
):
    """
    Romanian mode:
    Pull from selected Romanian RSS sources and translate content fields to English
    for downstream synthesis/relevance.
    """
    return _collect_translated_rss_articles(
        query_list=query_list,
        source_profiles=source_profiles,
        article_counter=article_counter,
        source_language_code="ro",
        source_label="Romanian",
        return_stats=return_stats,
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max,
    )

    collector_runtime_stats = {"source_errors": [], "circuit_skips": [], "source_raw_counts": {}}
    all_items = []
    for profile in source_profiles:
        all_items.extend(
            _collect_rss_items_from_urls(
                profile["urls"],
                source_name=profile["name"],
                source_language="ro",
                source_factuality=profile["factuality"],
                stats_bucket=collector_runtime_stats,
            )
        )

    if not all_items:
        if return_stats:
            return [], _merge_collector_stats(
                _build_collector_stats([], [], []),
                collector_runtime_stats,
            )
        return []

    scored_items = []
    for item in all_items:
        searchable_text = _normalize_text(
            f"{item.get('title_original', '')} {item.get('description_original', '')}"
        )
        match_score, high_signal_score, latam_score = _score_item_match(searchable_text, query_terms)
        scored_items.append((item, match_score, high_signal_score, latam_score))

    filtered_items = _filter_scored_items(scored_items, query_terms) if query_terms else scored_items

    if not filtered_items:
        if query_terms:
            if return_stats:
                return [], _build_collector_stats(all_items, [], [])
            return []
        filtered_items = [(item, 0, 0, 0) for item in all_items]

    filtered_items.sort(
        key=lambda pair: (pair[2], pair[1], pair[0].get("publishedAt", "")),
        reverse=True
    )

    seen_keys = set()
    output = []
    for item, _score, _hs, _ls in filtered_items:
        dedup_key = (item.get("title_original", ""), item.get("url", ""))
        if dedup_key in seen_keys:
            continue

        title_original = item.get("title_original", "")
        description_original = item.get("description_original", "")

        title_en = translate_text_google(
            title_original, target_language="en", source_language="ro"
        )
        description_en = translate_text_google(
            description_original, target_language="en", source_language="ro"
        )

        output.append(
            {
                "title": title_en or title_original,
                "title_original": title_original,
                "description": description_en or description_original,
                "description_original": description_original,
                "url": item.get("url", ""),
                "publishedAt": item.get("publishedAt", ""),
                "source": item.get("source", "Romanian RSS"),
                "source_language": "ro",
                "source_factuality": item.get("source_factuality", "unknown"),
            }
        )
        seen_keys.add(dedup_key)

        if len(output) >= article_counter:
            break

    stats = _merge_collector_stats(
        _build_collector_stats(all_items, filtered_items, output),
        collector_runtime_stats,
    )
    if return_stats:
        return output, stats
    return output


def _collect_italian_articles(
    query_list,
    source_profiles,
    article_counter=30,
    return_stats=False,
    recency_days_min=None,
    recency_days_max=None,
):
    """
    Italian mode:
    Pull from selected Italian RSS sources and translate content fields to English
    for downstream synthesis/relevance.
    """
    return _collect_translated_rss_articles(
        query_list=query_list,
        source_profiles=source_profiles,
        article_counter=article_counter,
        source_language_code="it",
        source_label="Italian",
        return_stats=return_stats,
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max,
    )

    collector_runtime_stats = {"source_errors": [], "circuit_skips": [], "source_raw_counts": {}}
    all_items = []
    for profile in source_profiles:
        all_items.extend(
            _collect_rss_items_from_urls(
                profile["urls"],
                source_name=profile["name"],
                source_language="it",
                source_factuality=profile["factuality"],
                stats_bucket=collector_runtime_stats,
            )
        )

    if not all_items:
        if return_stats:
            return [], _merge_collector_stats(
                _build_collector_stats([], [], []),
                collector_runtime_stats,
            )
        return []

    scored_items = []
    for item in all_items:
        searchable_text = _normalize_text(
            f"{item.get('title_original', '')} {item.get('description_original', '')}"
        )
        match_score, high_signal_score, latam_score = _score_item_match(searchable_text, query_terms)
        scored_items.append((item, match_score, high_signal_score, latam_score))

    filtered_items = _filter_scored_items(scored_items, query_terms) if query_terms else scored_items

    if not filtered_items:
        if query_terms:
            if return_stats:
                return [], _build_collector_stats(all_items, [], [])
            return []
        filtered_items = [(item, 0, 0, 0) for item in all_items]

    filtered_items.sort(
        key=lambda pair: (pair[2], pair[1], pair[0].get("publishedAt", "")),
        reverse=True
    )

    seen_keys = set()
    output = []
    for item, _score, _hs, _ls in filtered_items:
        dedup_key = (item.get("title_original", ""), item.get("url", ""))
        if dedup_key in seen_keys:
            continue

        title_original = item.get("title_original", "")
        description_original = item.get("description_original", "")

        title_en = translate_text_google(
            title_original, target_language="en", source_language="it"
        )
        description_en = translate_text_google(
            description_original, target_language="en", source_language="it"
        )

        output.append(
            {
                "title": title_en or title_original,
                "title_original": title_original,
                "description": description_en or description_original,
                "description_original": description_original,
                "url": item.get("url", ""),
                "publishedAt": item.get("publishedAt", ""),
                "source": item.get("source", "Italian RSS"),
                "source_language": "it",
                "source_factuality": item.get("source_factuality", "unknown"),
            }
        )
        seen_keys.add(dedup_key)

        if len(output) >= article_counter:
            break

    stats = _merge_collector_stats(
        _build_collector_stats(all_items, filtered_items, output),
        collector_runtime_stats,
    )
    if return_stats:
        return output, stats
    return output


def _collect_turkish_articles(
    query_list,
    source_profiles,
    article_counter=30,
    return_stats=False,
    recency_days_min=None,
    recency_days_max=None,
):
    """
    Turkish mode:
    Pull from selected Turkish RSS sources and translate content fields to English
    for downstream synthesis/relevance.
    """
    return _collect_translated_rss_articles(
        query_list=query_list,
        source_profiles=source_profiles,
        article_counter=article_counter,
        source_language_code="tr",
        source_label="Turkish",
        return_stats=return_stats,
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max,
    )

    collector_runtime_stats = {"source_errors": [], "circuit_skips": [], "source_raw_counts": {}}
    all_items = []
    for profile in source_profiles:
        all_items.extend(
            _collect_rss_items_from_urls(
                profile["urls"],
                source_name=profile["name"],
                source_language="tr",
                source_factuality=profile["factuality"],
                stats_bucket=collector_runtime_stats,
            )
        )

    if not all_items:
        if return_stats:
            return [], _merge_collector_stats(
                _build_collector_stats([], [], []),
                collector_runtime_stats,
            )
        return []

    scored_items = []
    for item in all_items:
        searchable_text = _normalize_text(
            f"{item.get('title_original', '')} {item.get('description_original', '')}"
        )
        match_score, high_signal_score, latam_score = _score_item_match(searchable_text, query_terms)
        scored_items.append((item, match_score, high_signal_score, latam_score))

    filtered_items = _filter_scored_items(scored_items, query_terms) if query_terms else scored_items

    if not filtered_items:
        if query_terms:
            if return_stats:
                return [], _build_collector_stats(all_items, [], [])
            return []
        filtered_items = [(item, 0, 0, 0) for item in all_items]

    filtered_items.sort(
        key=lambda pair: (pair[2], pair[1], pair[0].get("publishedAt", "")),
        reverse=True
    )

    seen_keys = set()
    output = []
    for item, _score, _hs, _ls in filtered_items:
        dedup_key = (item.get("title_original", ""), item.get("url", ""))
        if dedup_key in seen_keys:
            continue

        title_original = item.get("title_original", "")
        description_original = item.get("description_original", "")

        title_en = translate_text_google(
            title_original, target_language="en", source_language="tr"
        )
        description_en = translate_text_google(
            description_original, target_language="en", source_language="tr"
        )

        output.append(
            {
                "title": title_en or title_original,
                "title_original": title_original,
                "description": description_en or description_original,
                "description_original": description_original,
                "url": item.get("url", ""),
                "publishedAt": item.get("publishedAt", ""),
                "source": item.get("source", "Turkish RSS"),
                "source_language": "tr",
                "source_factuality": item.get("source_factuality", "unknown"),
            }
        )
        seen_keys.add(dedup_key)

        if len(output) >= article_counter:
            break

    stats = _merge_collector_stats(
        _build_collector_stats(all_items, filtered_items, output),
        collector_runtime_stats,
    )
    if return_stats:
        return output, stats
    return output


def _collect_generic_language_rss_articles(
    query_list,
    source_profiles,
    article_counter=30,
    source_language_code="en",
    source_label="Language",
    return_stats=False,
    recency_days_min=None,
    recency_days_max=None,
):
    """
    Generic non-English RSS collector:
    - translate query into source language
    - collect from curated RSS feeds
    - translate content back to English for synthesis
    """
    return _collect_translated_rss_articles(
        query_list=query_list,
        source_profiles=source_profiles,
        article_counter=article_counter,
        source_language_code=source_language_code,
        source_label=source_label,
        return_stats=return_stats,
        requires_latam_intent=False,
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max,
    )

    collector_runtime_stats = {"source_errors": [], "circuit_skips": [], "source_raw_counts": {}}
    all_items = []
    for profile in source_profiles:
        all_items.extend(
            _collect_rss_items_from_urls(
                profile["urls"],
                source_name=profile["name"],
                source_language=source_language_code,
                source_factuality=profile["factuality"],
                stats_bucket=collector_runtime_stats,
            )
        )

    if not all_items:
        if return_stats:
            return [], _merge_collector_stats(
                _build_collector_stats([], [], []),
                collector_runtime_stats,
            )
        return []

    scored_items = []
    for item in all_items:
        searchable_text = _normalize_text(
            f"{item.get('title_original', '')} {item.get('description_original', '')}"
        )
        match_score, high_signal_score, latam_score = _score_item_match(searchable_text, query_terms)
        scored_items.append((item, match_score, high_signal_score, latam_score))

    filtered_items = _filter_scored_items(scored_items, query_terms) if query_terms else scored_items

    if not filtered_items:
        if query_terms:
            if return_stats:
                return [], _build_collector_stats(all_items, [], [])
            return []
        filtered_items = [(item, 0, 0, 0) for item in all_items]

    filtered_items.sort(
        key=lambda pair: (pair[2], pair[1], pair[0].get("publishedAt", "")),
        reverse=True,
    )

    seen_keys = set()
    output = []
    for item, _score, _hs, _ls in filtered_items:
        dedup_key = (item.get("title_original", ""), item.get("url", ""))
        if dedup_key in seen_keys:
            continue

        title_original = item.get("title_original", "")
        description_original = item.get("description_original", "")

        title_en = translate_text_google(
            title_original, target_language="en", source_language=source_language_code
        )
        description_en = translate_text_google(
            description_original, target_language="en", source_language=source_language_code
        )

        thumbnail_url = str(item.get("thumbnail_url") or item.get("image_url") or item.get("resolved_thumbnail_url") or "").strip()
        resolved_thumbnail_url = str(item.get("resolved_thumbnail_url") or thumbnail_url or "").strip()
        resolved_source_url = str(item.get("resolved_source_url") or item.get("url") or "").strip()
        output.append(
            {
                "title": title_en or title_original,
                "title_original": title_original,
                "description": description_en or description_original,
                "description_original": description_original,
                "url": item.get("url", ""),
                "publishedAt": item.get("publishedAt", ""),
                "source": item.get("source", f"{source_label} RSS"),
                "source_language": source_language_code,
                "source_factuality": item.get("source_factuality", "unknown"),
                "thumbnail_url": thumbnail_url,
                "image_url": thumbnail_url,
                "resolved_thumbnail_url": resolved_thumbnail_url,
                "resolved_source_url": resolved_source_url,
            }
        )
        seen_keys.add(dedup_key)

        if len(output) >= article_counter:
            break

    stats = _merge_collector_stats(
        _build_collector_stats(all_items, filtered_items, output),
        collector_runtime_stats,
    )
    if return_stats:
        return output, stats
    return output


def _collect_chinese_articles(
    query_list,
    source_profiles,
    article_counter=30,
    return_stats=False,
    recency_days_min=None,
    recency_days_max=None,
):
    return _collect_generic_language_rss_articles(
        query_list=query_list,
        source_profiles=source_profiles,
        article_counter=article_counter,
        source_language_code="zh",
        source_label="Chinese",
        return_stats=return_stats,
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max,
    )


def _collect_korean_articles(
    query_list,
    source_profiles,
    article_counter=30,
    return_stats=False,
    recency_days_min=None,
    recency_days_max=None,
):
    return _collect_generic_language_rss_articles(
        query_list=query_list,
        source_profiles=source_profiles,
        article_counter=article_counter,
        source_language_code="ko",
        source_label="Korean",
        return_stats=return_stats,
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max,
    )


def _collect_hindi_articles(
    query_list,
    source_profiles,
    article_counter=30,
    return_stats=False,
    recency_days_min=None,
    recency_days_max=None,
):
    return _collect_generic_language_rss_articles(
        query_list=query_list,
        source_profiles=source_profiles,
        article_counter=article_counter,
        source_language_code="hi",
        source_label="Hindi",
        return_stats=return_stats,
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max,
    )


def _dedupe_source_profiles(source_profiles):
    deduped = []
    index_by_key = {}
    for profile in source_profiles or []:
        name = str((profile or {}).get("name") or "").strip()
        factuality = str((profile or {}).get("factuality") or "").strip().lower()
        urls = [str(url).strip() for url in (profile or {}).get("urls", []) if str(url).strip()]
        if not name or not factuality:
            continue

        key = (_normalize_ascii(name).lower(), factuality)
        if key not in index_by_key:
            index_by_key[key] = len(deduped)
            deduped.append({"name": name, "factuality": factuality, "urls": []})

        target = deduped[index_by_key[key]]
        existing = set(target["urls"])
        for url in urls:
            if url not in existing:
                target["urls"].append(url)
                existing.add(url)

    return deduped


def _select_source_profiles(source_language, factuality):
    if source_language == "english":
        very_high_profiles = [
            {"name": "ABC News", "factuality": "very_high", "urls": [ABC_NEWS_RSS_URL]},
            {"name": "Associated Press", "factuality": "very_high", "urls": [AP_NEWS_RSS_URL]},
            {"name": "Reuters", "factuality": "very_high", "urls": [REUTERS_RSS_URL]},
            {"name": "Rutland Herald", "factuality": "very_high", "urls": [RUTLAND_HERALD_RSS_URL]},
            {"name": "CTV News", "factuality": "very_high", "urls": [CTV_NEWS_RSS_URL]},
            {"name": "Evening Standard", "factuality": "very_high", "urls": [EVENING_STANDARD_RSS_URL]},
            {"name": "ESPN", "factuality": "very_high", "urls": [ESPN_RSS_URL]},
            {"name": "The Hindu", "factuality": "very_high", "urls": [THE_HINDU_RSS_URL]},
            {"name": "BBC News", "factuality": "very_high", "urls": [BBC_NEWS_RSS_URL]},
            {"name": "NPR", "factuality": "very_high", "urls": [NPR_RSS_URL]},
            {"name": "PBS NewsHour", "factuality": "very_high", "urls": [PBS_NEWSHOUR_RSS_URL]},
            {"name": "ProPublica", "factuality": "very_high", "urls": [PROPUBLICA_RSS_URL]},
            {
                "name": "Channel News Asia",
                "factuality": "very_high",
                "urls": [CHANNEL_NEWS_ASIA_RSS_URL, CHANNEL_NEWS_ASIA_RSS_FALLBACK_URL],
            },
            {"name": "CBC News", "factuality": "very_high", "urls": [CBC_NEWS_RSS_URL]},
            {"name": "Global News", "factuality": "very_high", "urls": [GLOBAL_NEWS_RSS_URL]},
            {"name": "CNN", "factuality": "very_high", "urls": [CNN_RSS_URL]},
            {"name": "KIFI", "factuality": "very_high", "urls": [KIFI_RSS_URL]},
            {"name": "WXOW", "factuality": "very_high", "urls": [WXOW_RSS_URL]},
            {"name": "NBC News", "factuality": "very_high", "urls": [NBC_NEWS_RSS_URL]},
            {"name": "The Moscow Times", "factuality": "very_high", "urls": [THE_MOSCOW_TIMES_RSS_URL]},
            {"name": "Sydney Morning Herald", "factuality": "very_high", "urls": [SYDNEY_MORNING_HERALD_RSS_URL]},
            {"name": "ABC Australia", "factuality": "very_high", "urls": [ABC_AUSTRALIA_RSS_URL]},
            {"name": "CNBC", "factuality": "very_high", "urls": [CNBC_RSS_URL]},
            {"name": "Winnipeg Free Press", "factuality": "very_high", "urls": [WINNIPEG_FREE_PRESS_RSS_URL]},
            {"name": "Newsday", "factuality": "very_high", "urls": [NEWSDAY_RSS_URL]},
            {"name": "Oskaloosa Herald", "factuality": "very_high", "urls": [OSKALOOSA_HERALD_RSS_URL]},
            {"name": "Devdiscourse", "factuality": "very_high", "urls": [DEVDISCOURSE_RSS_URL]},
            {"name": "Ottumwa Courier", "factuality": "very_high", "urls": [OTTUMWA_COURIER_RSS_URL]},
            {"name": "readingeagle", "factuality": "very_high", "urls": [READINGEAGLE_RSS_URL]},
            {"name": "WBOC 16", "factuality": "very_high", "urls": [WBOC_16_RSS_URL]},
            {"name": "Idaho Press", "factuality": "very_high", "urls": [IDAHO_PRESS_RSS_URL]},
            {"name": "castanet.net", "factuality": "very_high", "urls": [CASTANET_RSS_URL]},
            {"name": "Watauga Democrat", "factuality": "very_high", "urls": [WATAUGA_DEMOCRAT_RSS_URL]},
            {"name": "Runner's World", "factuality": "very_high", "urls": [RUNNERS_WORLD_RSS_URL]},
            {"name": "Heavy", "factuality": "very_high", "urls": [HEAVY_RSS_URL]},
            {"name": "9News", "factuality": "very_high", "urls": [NINE_NEWS_AU_RSS_URL]},
            {"name": "Benzinga", "factuality": "very_high", "urls": [BENZINGA_RSS_URL]},
            {"name": "InsideNoVA.com", "factuality": "very_high", "urls": [INSIDENOVA_RSS_URL]},
            {"name": "Washington Top News", "factuality": "very_high", "urls": [WASHINGTON_TOP_NEWS_RSS_URL]},
            {"name": "Daily Local News", "factuality": "very_high", "urls": [DAILY_LOCAL_NEWS_RSS_URL]},
            {"name": "Interesting Engineering", "factuality": "very_high", "urls": [INTERESTING_ENGINEERING_RSS_URL]},
            {"name": "Al-Monitor", "factuality": "very_high", "urls": [AL_MONITOR_RSS_URL]},
            {"name": "IFLScience", "factuality": "very_high", "urls": [IFLSCIENCE_RSS_URL]},
            {"name": "Phys.org", "factuality": "very_high", "urls": [PHYS_ORG_RSS_URL]},
            {"name": "Bloomberg", "factuality": "very_high", "urls": [BLOOMBERG_RSS_URL]},
            {"name": "The Korea Times", "factuality": "very_high", "urls": [KOREA_TIMES_RSS_URL]},
        ]
        high_profiles = [
            {"name": "The Washington Post", "factuality": "high", "urls": [WASHINGTON_POST_RSS_URL]},
            {"name": "The Hamilton Spectator", "factuality": "high", "urls": [HAMILTON_SPEC_RSS_URL]},
            {"name": "The Independent", "factuality": "high", "urls": [INDEPENDENT_UK_RSS_URL]},
            {"name": "WBAL-TV", "factuality": "high", "urls": [WBAL_TOPSTORIES_RSS_URL]},
            {"name": "The Straits Times", "factuality": "high", "urls": [STRAITS_TIMES_OPML_URL]},
            {"name": "City News", "factuality": "high", "urls": [CITY_NEWS_RSS_URL]},
            {"name": "The Record", "factuality": "high", "urls": [THE_RECORD_RSS_URL]},
            {"name": "The Toronto Star", "factuality": "high", "urls": [TORONTO_STAR_RSS_URL]},
            {
                "name": "Rocky Mountain Outlook",
                "factuality": "high",
                "urls": [ROCKY_MOUNTAIN_OUTLOOK_RSS_URL, ROCKY_MOUNTAIN_OUTLOOK_RSS_FALLBACK_URL],
            },
            {"name": "CP24", "factuality": "high", "urls": [CP24_RSS_URL]},
            {"name": "Manchester Evening News", "factuality": "high", "urls": [MANCHESTER_EVENING_NEWS_RSS_URL]},
            {"name": "Newsweek", "factuality": "high", "urls": [NEWSWEEK_RSS_URL]},
            {"name": "KESQ", "factuality": "high", "urls": [KESQ_RSS_URL]},
            {"name": "KEYT", "factuality": "high", "urls": [KEYT_RSS_URL]},
            {"name": "KMIZ", "factuality": "high", "urls": [KMIZ_RSS_URL]},
            {"name": "KVIA", "factuality": "high", "urls": [KVIA_RSS_URL]},
            {"name": "The Hill", "factuality": "high", "urls": [THE_HILL_RSS_URL]},
            {"name": "USA Today", "factuality": "high", "urls": [USA_TODAY_RSS_URL]},
            {"name": "KRDO", "factuality": "high", "urls": [KRDO_RSS_URL]},
            {"name": "Sports Illustrated", "factuality": "high", "urls": [SPORTS_ILLUSTRATED_RSS_URL]},
            {"name": "India TV News", "factuality": "high", "urls": [INDIA_TV_NEWS_RSS_URL]},
            {"name": "Indian Express", "factuality": "high", "urls": [INDIAN_EXPRESS_RSS_URL]},
            {"name": "Firstpost News", "factuality": "high", "urls": [FIRSTPOST_NEWS_RSS_URL]},
            {"name": "Al Jazeera", "factuality": "high", "urls": [AL_JAZEERA_RSS_URL]},
            {"name": "Wales Online", "factuality": "high", "urls": [WALES_ONLINE_RSS_URL]},
            {"name": "Sky News UK", "factuality": "high", "urls": [SKY_NEWS_UK_RSS_URL]},
            {"name": "The National", "factuality": "high", "urls": [THE_NATIONAL_RSS_URL]},
            {"name": "Herald Sun", "factuality": "high", "urls": [HERALD_SUN_RSS_URL]},
            {"name": "News", "factuality": "high", "urls": [NEWS_COM_AU_RSS_URL]},
            {"name": "The Age", "factuality": "high", "urls": [THE_AGE_RSS_URL]},
            {"name": "The West Australian", "factuality": "high", "urls": [THE_WEST_AUSTRALIAN_RSS_URL]},
            {"name": "7NEWS Australia", "factuality": "high", "urls": [SEVEN_NEWS_AU_RSS_URL]},
            {"name": "WA today", "factuality": "high", "urls": [WA_TODAY_RSS_URL]},
            {"name": "The Canberra Times", "factuality": "high", "urls": [CANBERRA_TIMES_RSS_URL]},
            {"name": "The Epoch Times", "factuality": "high", "urls": [EPOCH_TIMES_RSS_URL]},
            {"name": "Raw Story", "factuality": "high", "urls": [RAW_STORY_RSS_URL]},
            {"name": "PR Newswire", "factuality": "high", "urls": [PR_NEWSWIRE_RSS_URL]},
            {"name": "The Citizen", "factuality": "high", "urls": [THE_CITIZEN_RSS_URL]},
            {"name": "allAfrica", "factuality": "high", "urls": [ALL_AFRICA_RSS_URL]},
            {"name": "News24", "factuality": "high", "urls": [NEWS24_RSS_URL]},
            {"name": "Daily Post Nigeria", "factuality": "high", "urls": [DAILY_POST_NIGERIA_RSS_URL]},
            {"name": "Cecil Daily", "factuality": "high", "urls": [CECIL_DAILY_RSS_URL]},
            {"name": "Beckley Register-Herald", "factuality": "high", "urls": [BECKLEY_REGISTER_HERALD_RSS_URL]},
            {"name": "Beloit Daily News", "factuality": "high", "urls": [BELOIT_DAILY_NEWS_RSS_URL]},
            {"name": "flamboroughtoday.com", "factuality": "high", "urls": [FLAMBOROUGHTODAY_RSS_URL]},
            {"name": "National Review", "factuality": "high", "urls": [NATIONAL_REVIEW_RSS_URL]},
            {"name": "KTEN", "factuality": "high", "urls": [KTEN_RSS_URL]},
            {"name": "ashepostandtimes.com", "factuality": "high", "urls": [ASHEPOSTANDTIMES_RSS_URL]},
            {"name": "Daily Post-Athenian", "factuality": "high", "urls": [DAILY_POST_ATHENIAN_RSS_URL]},
            {"name": "The Elkhart Truth", "factuality": "high", "urls": [ELKHART_TRUTH_RSS_URL]},
            {"name": "goSkagit", "factuality": "high", "urls": [GOSKAGIT_RSS_URL]},
            {"name": "perspectivemedia.com", "factuality": "high", "urls": [PERSPECTIVE_MEDIA_RSS_URL]},
            {"name": "PerthNow", "factuality": "high", "urls": [PERTHNOW_RSS_URL]},
            {"name": "thepress.net", "factuality": "high", "urls": [THEPRESS_NET_RSS_URL]},
            {"name": "The South African", "factuality": "high", "urls": [THE_SOUTH_AFRICAN_RSS_URL]},
            {"name": "Daily Trust", "factuality": "high", "urls": [DAILY_TRUST_RSS_URL]},
            {"name": "Buenos Aires Times", "factuality": "high", "urls": [BUENOS_AIRES_TIMES_RSS_URL]},
            {"name": "Jacobin", "factuality": "high", "urls": [JACOBIN_RSS_URL]},
            {"name": "Boston Herald", "factuality": "high", "urls": [BOSTON_HERALD_RSS_URL]},
            {"name": "KPVI", "factuality": "high", "urls": [KPVI_RSS_URL]},
            {"name": "Futurism", "factuality": "high", "urls": [FUTURISM_RSS_URL]},
            {"name": "Financial Post", "factuality": "high", "urls": [FINANCIAL_POST_RSS_URL]},
        ]
        mixed_profiles = [
            {"name": "The Star (MY)", "factuality": "mixed", "urls": [THE_STAR_NATION_RSS_URL]},
            {"name": "Daily Express (UK)", "factuality": "mixed", "urls": [DAILY_EXPRESS_UK_RSS_URL]},
            {"name": "Daily Mirror (UK)", "factuality": "mixed", "urls": [DAILY_MIRROR_UK_RSS_URL]},
            {"name": "India Today", "factuality": "mixed", "urls": [INDIA_TODAY_RSS_URL]},
            {"name": "Times of India", "factuality": "mixed", "urls": [TIMES_OF_INDIA_RSS_URL]},
            {"name": "Fox News", "factuality": "mixed", "urls": [FOX_NEWS_RSS_URL]},
            {"name": "New York Post", "factuality": "mixed", "urls": [NEW_YORK_POST_RSS_URL]},
            {"name": "NDTV", "factuality": "mixed", "urls": [NDTV_RSS_URL]},
            {"name": "Live Mint", "factuality": "mixed", "urls": [LIVE_MINT_RSS_URL]},
            {"name": "Breitbart", "factuality": "mixed", "urls": [BREITBART_RSS_URL]},
            {"name": "The Manila Times", "factuality": "mixed", "urls": [MANILA_TIMES_RSS_URL]},
            {"name": "IOL", "factuality": "mixed", "urls": [IOL_RSS_URL]},
            {"name": "The Independent (US)", "factuality": "mixed", "urls": [INDEPENDENT_US_RSS_URL]},
            {"name": "GB News", "factuality": "mixed", "urls": [GB_NEWS_RSS_URL]},
            {"name": "1010 WCSI", "factuality": "mixed", "urls": [WCSI_1010_RSS_URL]},
            {"name": "Essentially Sports", "factuality": "mixed", "urls": [ESSENTIALLY_SPORTS_RSS_URL]},
            {"name": "Sportskeeda", "factuality": "mixed", "urls": [SPORTSKEEDA_RSS_URL]},
            {"name": "Latestly", "factuality": "mixed", "urls": [LATESTLY_RSS_URL]},
            {"name": "The Siasat Daily", "factuality": "mixed", "urls": [THE_SIASAT_DAILY_RSS_URL]},
            {"name": "DNyuz", "factuality": "mixed", "urls": [DNYUZ_RSS_URL]},
            {"name": "One News Page", "factuality": "mixed", "urls": [ONE_NEWS_PAGE_RSS_URL]},
            {"name": "Premium Times Nigeria", "factuality": "mixed", "urls": [PREMIUM_TIMES_NIGERIA_RSS_URL]},
        ]
        unknown_profiles = [
            {"name": "Sportsnet", "factuality": "unknown", "urls": [SPORTSNET_RSS_URL]},
            {"name": "KULR-TV", "factuality": "unknown", "urls": [KULR_TV_RSS_URL]},
            {"name": "The Economic Times", "factuality": "unknown", "urls": [ECONOMIC_TIMES_RSS_URL]},
            {"name": "Brisbane Times", "factuality": "unknown", "urls": [BRISBANE_TIMES_RSS_URL]},
            {"name": "eNCA", "factuality": "unknown", "urls": [ENCA_RSS_URL]},
            {"name": "Capital FM Kenya", "factuality": "unknown", "urls": [CAPITAL_FM_KENYA_RSS_URL]},
            {"name": "Sahara Reporters", "factuality": "unknown", "urls": [SAHARA_REPORTERS_RSS_URL]},
            {"name": "My Mother Lode", "factuality": "unknown", "urls": [MY_MOTHER_LODE_RSS_URL]},
            {"name": "Yankton Press & Dakotan", "factuality": "unknown", "urls": [YANKTON_PRESS_DAKOTAN_RSS_URL]},
            {"name": "Free Malaysia Today News", "factuality": "unknown", "urls": [FREE_MALAYSIA_TODAY_RSS_URL]},
            {"name": "Upstract", "factuality": "unknown", "urls": [UPSTRACT_RSS_URL]},
            {"name": "kioncentralcoast.com", "factuality": "unknown", "urls": [KIONCENTRALCOAST_RSS_URL]},
            {"name": "democraticaccent.com", "factuality": "unknown", "urls": [DEMOCRATICACCENT_RSS_URL]},
            {"name": "BizToc", "factuality": "unknown", "urls": [BIZTOC_RSS_URL]},
            {"name": "Columbia Gorge News", "factuality": "unknown", "urls": [COLUMBIA_GORGE_NEWS_RSS_URL]},
            {"name": "Delaware Business Now", "factuality": "unknown", "urls": [DELAWARE_BUSINESS_NOW_RSS_URL]},
            {"name": "El Paso Inc.", "factuality": "unknown", "urls": [EL_PASO_INC_RSS_URL]},
            {"name": "The Guam Daily Post", "factuality": "unknown", "urls": [GUAM_DAILY_POST_RSS_URL]},
            {"name": "foxwilmington.com", "factuality": "unknown", "urls": [FOX_WILMINGTON_RSS_URL]},
            {"name": "Athletics Illustrated", "factuality": "unknown", "urls": [ATHLETICS_ILLUSTRATED_RSS_URL]},
            {"name": "Canadian Running Magazine", "factuality": "unknown", "urls": [CANADIAN_RUNNING_MAGAZINE_RSS_URL]},
            {"name": "Track & Field News", "factuality": "unknown", "urls": [TRACK_FIELD_NEWS_RSS_URL]},
            {"name": "Athletics Weekly", "factuality": "unknown", "urls": [ATHLETICS_WEEKLY_RSS_URL]},
            {"name": "Total Pro Sports", "factuality": "unknown", "urls": [TOTAL_PRO_SPORTS_RSS_URL]},
            {"name": "NEWS9 LIVE", "factuality": "unknown", "urls": [NEWS9_LIVE_RSS_URL]},
            {"name": "NewsDrum", "factuality": "unknown", "urls": [NEWSDRUM_RSS_URL]},
            {"name": "Ashley News Observer", "factuality": "unknown", "urls": [ASHLEY_NEWS_OBSERVER_RSS_URL]},
            {"name": "Run Blog Run", "factuality": "unknown", "urls": [RUN_BLOG_RUN_RSS_URL]},
            {"name": "madhyamamonline.com", "factuality": "unknown", "urls": [MADHYAMAM_ONLINE_RSS_URL]},
            {"name": "Nemos News Network", "factuality": "unknown", "urls": [NEMOS_NEWS_NETWORK_RSS_URL]},
            {"name": "stocktitan.net", "factuality": "unknown", "urls": [STOCKTITAN_RSS_URL]},
            {"name": "ts2.tech", "factuality": "unknown", "urls": [TS2_TECH_RSS_URL]},
            {"name": "Pop News", "factuality": "unknown", "urls": [POP_NEWS_RSS_URL]},
            {"name": "Briefly", "factuality": "unknown", "urls": [BRIEFLY_RSS_URL]},
            {"name": "insidepolitic.co.za", "factuality": "unknown", "urls": [INSIDEPOLITIC_ZA_RSS_URL]},
            {"name": "Legit.ng - Nigeria news.", "factuality": "unknown", "urls": [LEGIT_NG_RSS_URL]},
            {"name": "mediatalkafrica.com", "factuality": "unknown", "urls": [MEDIATALKAFRICA_RSS_URL]},
            {"name": "The Podium Media", "factuality": "unknown", "urls": [THE_PODIUM_MEDIA_RSS_URL]},
            {"name": "The Whistler Nigeria", "factuality": "unknown", "urls": [THE_WHISTLER_NIGERIA_RSS_URL]},
            {"name": "snl24.com", "factuality": "unknown", "urls": [SNL24_RSS_URL]},
            {"name": "Sunday World", "factuality": "unknown", "urls": [SUNDAY_WORLD_RSS_URL]},
            {"name": "KahawaTungu", "factuality": "unknown", "urls": [KAHAWATUNGU_RSS_URL]},
            {"name": "Kenya Times Trending, Breaking News and Videos", "factuality": "unknown", "urls": [KENYA_TIMES_RSS_URL]},
            {"name": "Tuko.co.ke - Kenya news.", "factuality": "unknown", "urls": [TUKO_KE_RSS_URL]},
            {"name": "Flying Eze", "factuality": "unknown", "urls": [FLYING_EZE_RSS_URL]},
            {"name": "National Accord Newspaper", "factuality": "unknown", "urls": [NATIONAL_ACCORD_NEWSPAPER_RSS_URL]},
            {"name": "Nigerian News. Latest Nigeria News. Your online Nigerian Newspaper.", "factuality": "unknown", "urls": [NIGERIAN_NEWS_ONLINE_RSS_URL]},
            {"name": "thengblog.com.ng", "factuality": "unknown", "urls": [THENGBLOG_RSS_URL]},
            {"name": "tvcnews.tv", "factuality": "unknown", "urls": [TVCNEWS_RSS_URL]},
            {"name": "GistReel", "factuality": "unknown", "urls": [GISTREEL_RSS_URL]},
            {"name": "The Bulrushes", "factuality": "unknown", "urls": [THE_BULRUSHES_RSS_URL]},
            {"name": "Floyd Chronicle & Times", "factuality": "unknown", "urls": [FLOYD_CHRONICLE_TIMES_RSS_URL]},
            {"name": "Webster County Citizen", "factuality": "unknown", "urls": [WEBSTER_COUNTY_CITIZEN_RSS_URL]},
            {"name": "mykxlg.com", "factuality": "unknown", "urls": [MYKXLG_RSS_URL]},
            {"name": "Stabroek News", "factuality": "unknown", "urls": [STABROEK_NEWS_RSS_URL]},
            {"name": "Demerara Waves", "factuality": "unknown", "urls": [DEMERARA_WAVES_RSS_URL]},
            {"name": "Guyana Chronicle", "factuality": "unknown", "urls": [GUYANA_CHRONICLE_RSS_URL]},
            {"name": "Guyana Times", "factuality": "unknown", "urls": [GUYANA_TIMES_RSS_URL]},
            {"name": "INews Guyana", "factuality": "unknown", "urls": [INEWS_GUYANA_RSS_URL]},
            {"name": "News Room Guyana", "factuality": "unknown", "urls": [NEWSROOM_GUYANA_RSS_URL]},
            {"name": "NationNews", "factuality": "unknown", "urls": [NATIONNEWS_RSS_URL]},
            {"name": "Caribbean and Latin America Daily News", "factuality": "unknown", "urls": [CARIBBEAN_LATAM_DAILY_RSS_URL]},
            {"name": "Barbados Today", "factuality": "unknown", "urls": [BARBADOS_TODAY_RSS_URL]},
            {"name": "CBC Barbados", "factuality": "unknown", "urls": [CBC_BARBADOS_RSS_URL]},
            {"name": "Korea JoongAng Daily", "factuality": "unknown", "urls": [KOREA_JOONGANG_DAILY_RSS_URL]},
            {"name": "The News Mill", "factuality": "unknown", "urls": [THE_NEWS_MILL_RSS_URL]},
        ]
        low_profiles = [
            {"name": "Zero Hedge", "factuality": "low", "urls": [ZERO_HEDGE_RSS_URL]},
        ]
        very_low_profiles = [
            {"name": "InfoWars", "factuality": "very_low", "urls": [INFOWARS_RSS_URL]},
        ]

        if factuality == "very_high":
            return very_high_profiles
        if factuality == "high":
            return high_profiles
        if factuality == "mixed":
            return mixed_profiles
        if factuality == "unknown":
            return unknown_profiles
        if factuality == "low":
            return low_profiles
        if factuality == "very_low":
            return very_low_profiles
        return very_high_profiles + high_profiles

    if source_language == "portuguese":
        high_profiles = [
            {"name": "Globo", "factuality": "high", "urls": [GLOBO_RSS_URL]},
            {"name": "CartaCapital", "factuality": "high", "urls": [CARTACAPITAL_RSS_URL]},
        ]
        unknown_profiles = [
            {"name": "Jovem Pan News", "factuality": "unknown", "urls": [JOVEM_PAN_NEWS_RSS_URL]},
            {"name": "Folha de S.Paulo", "factuality": "unknown", "urls": [FOLHA_SP_RSS_URL]},
            {"name": "CNN Brasil", "factuality": "unknown", "urls": [CNN_BRASIL_RSS_URL]},
            {"name": "UOL", "factuality": "unknown", "urls": [UOL_RSS_URL]},
        ]
        if factuality == "high":
            return high_profiles
        if factuality == "unknown":
            return unknown_profiles
        if factuality in {"very_high", "mixed", "low", "very_low"}:
            return []
        return high_profiles

    if source_language == "ukrainian":
        high_profiles = [
            {"name": "censor.net", "factuality": "high", "urls": [CENSOR_NET_RSS_URL]},
        ]
        mixed_profiles = [
            {"name": "Kyiv Post", "factuality": "mixed", "urls": [KYIV_POST_RSS_URL]},
        ]
        unknown_profiles = [
            {"name": "babel.ua", "factuality": "unknown", "urls": [BABEL_UA_RSS_URL]},
            {"name": "liga.net", "factuality": "unknown", "urls": [LIGA_NET_RSS_URL]},
            {"name": "rbc.ua", "factuality": "unknown", "urls": [RBC_UA_RSS_URL]},
            {"name": "TSN.ua", "factuality": "unknown", "urls": [TSN_UA_RSS_URL]},
            {"name": "ZN.UA", "factuality": "unknown", "urls": [ZN_UA_RSS_URL]},
            {"name": "Korrespondent.net", "factuality": "unknown", "urls": [KORRESPONDENT_RSS_URL]},
            {"name": "unn.ua", "factuality": "unknown", "urls": [UNN_UA_RSS_URL]},
            {"name": "espreso.tv", "factuality": "unknown", "urls": [ESPRESO_TV_RSS_URL]},
            {"name": "glavcom.ua", "factuality": "unknown", "urls": [GLAVCOM_UA_RSS_URL]},
        ]
        if factuality == "high":
            return high_profiles
        if factuality == "mixed":
            return mixed_profiles
        if factuality == "unknown":
            return unknown_profiles
        if factuality in {"very_high", "low", "very_low"}:
            return []
        return high_profiles

    if source_language == "russian":
        high_profiles = [
            {"name": "Meduza", "factuality": "high", "urls": [MEDUZA_RSS_URL]},
            {"name": "Mediazona", "factuality": "high", "urls": [MEDIAZONA_RSS_URL]},
            {"name": "charter97.org", "factuality": "high", "urls": [CHARTER97_RSS_URL]},
        ]
        unknown_profiles = [
            {"name": "currenttime.tv", "factuality": "unknown", "urls": [CURRENTTIME_TV_RSS_URL]},
            {"name": "RTVI", "factuality": "unknown", "urls": [RTVI_RSS_URL]},
            {"name": "istories.media", "factuality": "unknown", "urls": [ISTORIES_MEDIA_RSS_URL]},
        ]
        if factuality == "high":
            return high_profiles
        if factuality == "unknown":
            return unknown_profiles
        if factuality in {"very_high", "mixed", "low", "very_low"}:
            return []
        return high_profiles

    if source_language == "romanian":
        high_profiles = [
            {"name": "Digi 24", "factuality": "high", "urls": [DIGI24_RSS_URL]},
            {"name": "Hot News", "factuality": "high", "urls": [HOTNEWS_RO_RSS_URL]},
            {"name": "News.ro", "factuality": "high", "urls": [NEWS_RO_RSS_URL]},
        ]
        mixed_profiles = [
            {"name": "REALITATEA.NET", "factuality": "mixed", "urls": [REALITATEA_RSS_URL]},
            {"name": "romaniatv.net", "factuality": "mixed", "urls": [ROMANIA_TV_RSS_URL]},
        ]
        unknown_profiles = [
            {"name": "Adevarul", "factuality": "unknown", "urls": [ADEVARUL_RSS_URL]},
            {"name": "antena3.ro", "factuality": "unknown", "urls": [ANTENA3_RO_RSS_URL]},
            {"name": "Stirile Antena 1 Observator", "factuality": "unknown", "urls": [OBSERVATORNEWS_RSS_URL]},
            {"name": "Stirile Pro TV", "factuality": "unknown", "urls": [STIRILE_PROTV_RSS_URL]},
            {"name": "Mediafax", "factuality": "unknown", "urls": [MEDIAFAX_RSS_URL]},
        ]
        if factuality == "high":
            return high_profiles
        if factuality == "mixed":
            return mixed_profiles
        if factuality == "unknown":
            return unknown_profiles
        if factuality in {"very_high", "low", "very_low"}:
            return []
        return high_profiles

    if source_language == "italian":
        unknown_profiles = [
            {"name": "Internazionale", "factuality": "unknown", "urls": [INTERNAZIONALE_RSS_URL]},
        ]
        if factuality == "unknown":
            return unknown_profiles
        if factuality in {"very_high", "high", "mixed", "low", "very_low"}:
            return []
        return []

    if source_language == "turkish":
        mixed_profiles = [
            {"name": "Anadolu Ajansi", "factuality": "mixed", "urls": [ANADOLU_AJANSI_RSS_URL]},
        ]
        if factuality == "mixed":
            return mixed_profiles
        if factuality in {"very_high", "high", "unknown", "low", "very_low"}:
            return []
        return []

    if source_language == "chinese":
        high_profiles = [
            {"name": "CGTN", "factuality": "high", "urls": [CGTN_CN_RSS_URL]},
            {"name": "South China Morning Post", "factuality": "high", "urls": [SCMP_CN_RSS_URL]},
        ]
        mixed_profiles = [
            {"name": "Global Times", "factuality": "mixed", "urls": [GLOBAL_TIMES_CN_RSS_URL]},
            {"name": "China Daily", "factuality": "mixed", "urls": [CHINA_DAILY_CN_RSS_URL]},
            {"name": "Xinhua", "factuality": "mixed", "urls": [XINHUA_CN_RSS_URL]},
        ]
        unknown_profiles = [
            {"name": "Epoch Times (Chinese)", "factuality": "unknown", "urls": [EPOCH_TIMES_CN_RSS_URL]},
            {"name": "Ecns", "factuality": "unknown", "urls": [ECNS_CN_RSS_URL]},
        ]
        if factuality == "high":
            return high_profiles
        if factuality == "mixed":
            return mixed_profiles
        if factuality == "unknown":
            return unknown_profiles
        if factuality in {"very_high", "low", "very_low"}:
            return []
        return high_profiles

    if source_language == "korean":
        high_profiles = [
            {"name": "Yonhap", "factuality": "high", "urls": [YONHAP_RSS_URL]},
        ]
        mixed_profiles = [
            {"name": "Chosun Ilbo", "factuality": "mixed", "urls": [CHOSUN_ILBO_RSS_URL]},
        ]
        unknown_profiles = [
            {"name": "Naver", "factuality": "unknown", "urls": [NAVER_RSS_URL]},
            {"name": "ddaily.co.kr", "factuality": "unknown", "urls": [DDAILY_RSS_URL]},
        ]
        if factuality == "high":
            return high_profiles
        if factuality == "mixed":
            return mixed_profiles
        if factuality == "unknown":
            return unknown_profiles
        if factuality in {"very_high", "low", "very_low"}:
            return []
        return high_profiles

    if source_language == "hindi":
        unknown_profiles = [
            {"name": "awazthevoice.in", "factuality": "unknown", "urls": [AWAZ_THE_VOICE_RSS_URL]},
        ]
        if factuality == "unknown":
            return unknown_profiles
        if factuality in {"very_high", "high", "mixed", "low", "very_low"}:
            return []
        return []

    if source_language == "spanish":
        very_high_profiles = [
            {
                "name": "El Pais",
                "factuality": "very_high",
                "urls": [
                    EL_PAIS_RSS_URL,
                    EL_PAIS_AMERICA_RSS_URL,
                    EL_PAIS_INTERNACIONAL_RSS_URL,
                    EL_PAIS_RSS_FALLBACK_URL,
                ],
            },
            {"name": "El Mundo", "factuality": "very_high", "urls": [EL_MUNDO_RSS_URL]},
            {"name": "La Vanguardia", "factuality": "very_high", "urls": [LA_VANGUARDIA_RSS_URL]},
            {"name": "20minutos", "factuality": "very_high", "urls": [TWENTY_MINUTOS_RSS_URL]},
            {"name": "Infobae", "factuality": "very_high", "urls": [INFOBAE_RSS_URL]},
            {"name": "La Nacion", "factuality": "very_high", "urls": [LA_NACION_RSS_URL]},
        ]
        high_profiles = [
            {"name": "ABC", "factuality": "high", "urls": [ABC_ES_RSS_URL]},
            {"name": "noticiasya.com", "factuality": "high", "urls": [NOTICIASYA_RSS_URL]},
            {"name": "europapress.es", "factuality": "high", "urls": [EUROPAPRESS_RSS_URL]},
            {"name": "El Debate", "factuality": "high", "urls": [EL_DEBATE_RSS_URL]},
            {
                "name": "Clarin",
                "factuality": "high",
                "urls": [CLARIN_LO_ULTIMO_RSS_URL, CLARIN_POLITICA_RSS_URL, CLARIN_MUNDO_RSS_URL],
            },
            {"name": "eldiario.es", "factuality": "high", "urls": [ELDIARIO_ES_RSS_URL]},
            {"name": "Reforma", "factuality": "high", "urls": [REFORMA_RSS_URL]},
            {"name": "La Tercera", "factuality": "high", "urls": [LA_TERCERA_RSS_URL]},
            {
                "name": "BioBioChile",
                "factuality": "high",
                "urls": [BIOBIOCHILE_RSS_URL, BIOBIOCHILE_NEWS_SITEMAP_URL],
            },
            {"name": "Diario.mx", "factuality": "high", "urls": [DIARIO_MX_RSS_URL]},
            {"name": "El Financiero", "factuality": "high", "urls": [EL_FINANCIERO_RSS_URL]},
            {"name": "SDPNoticias", "factuality": "high", "urls": [SDPNOTICIAS_RSS_URL]},
        ]
        mixed_profiles = [
            {"name": "Libertad Digital", "factuality": "mixed", "urls": [LIBERTAD_DIGITAL_RSS_URL]},
        ]
        unknown_profiles = [
            {"name": "La Nacion (CL)", "factuality": "unknown", "urls": [LA_NACION_CL_RSS_URL]},
            {"name": "El Espanol", "factuality": "unknown", "urls": [EL_ESPANOL_RSS_URL]},
            {"name": "El Universal", "factuality": "unknown", "urls": [EL_UNIVERSAL_RSS_URL]},
            {"name": "El Periodico", "factuality": "unknown", "urls": [EL_PERIODICO_RSS_URL]},
            {"name": "OKDIARIO", "factuality": "unknown", "urls": [OKDIARIO_RSS_URL]},
            {"name": "The Objective | Periodismo ethos", "factuality": "unknown", "urls": [THE_OBJECTIVE_RSS_URL]},
            {"name": "elcorreogallego.es", "factuality": "unknown", "urls": [EL_CORREO_GALLEGO_RSS_URL]},
            {"name": "elcorreoweb.es", "factuality": "unknown", "urls": [EL_CORREO_WEB_RSS_URL]},
            {"name": "lacronicabadajoz.com", "factuality": "unknown", "urls": [LA_CRONICA_BADAJOZ_RSS_URL]},
            {"name": "VilaWeb.cat", "factuality": "unknown", "urls": [VILAWEB_RSS_URL]},
            {"name": "laprovincia.es", "factuality": "unknown", "urls": [LA_PROVINCIA_RSS_URL]},
            {"name": "informacion.es", "factuality": "unknown", "urls": [INFORMACION_ES_RSS_URL]},
            {"name": "Ámbito", "factuality": "unknown", "urls": [AMBITO_RSS_URL]},
            {"name": "elDiarioAR", "factuality": "unknown", "urls": [ELDIARIOAR_RSS_URL]},
            {"name": "Filo News", "factuality": "unknown", "urls": [FILO_NEWS_RSS_URL]},
            {"name": "Noticias Argentinas | Agencia de noticias", "factuality": "unknown", "urls": [NOTICIAS_ARGENTINAS_RSS_URL]},
            {"name": "Perfil", "factuality": "unknown", "urls": [PERFIL_RSS_URL]},
            {"name": "El Cronista", "factuality": "unknown", "urls": [EL_CRONISTA_RSS_URL]},
            {"name": "politicargentina.com", "factuality": "unknown", "urls": [POLITICARGENTINA_RSS_URL]},
            {"name": "#BorderPeriodismo", "factuality": "unknown", "urls": [BORDER_PERIODISMO_RSS_URL]},
            {"name": "diariopanorama.com", "factuality": "unknown", "urls": [DIARIOPANORAMA_RSS_URL]},
            {"name": "elCanciller", "factuality": "unknown", "urls": [ELCANCILLER_RSS_URL]},
            {"name": "lagaceta.com.ar", "factuality": "unknown", "urls": [LAGACETA_AR_RSS_URL]},
            {"name": "DataClave", "factuality": "unknown", "urls": [DATACLAVE_RSS_URL]},
            {"name": "El Intransigente", "factuality": "unknown", "urls": [EL_INTRANSIGENTE_RSS_URL]},
            {"name": "rionegro.com.ar", "factuality": "unknown", "urls": [RIONEGRO_AR_RSS_URL]},
            {"name": "SOMOS JUJUY", "factuality": "unknown", "urls": [SOMOS_JUJUY_RSS_URL]},
            {"name": "Revista Paparazzi", "factuality": "unknown", "urls": [REVISTA_PAPARAZZI_RSS_URL]},
            {"name": "ADNSur", "factuality": "unknown", "urls": [ADNSUR_RSS_URL]},
            {"name": "cambio21.cl", "factuality": "unknown", "urls": [CAMBIO21_CL_RSS_URL]},
            {"name": "CNN Chile", "factuality": "unknown", "urls": [CNN_CHILE_RSS_URL]},
            {"name": "pnt.cl", "factuality": "unknown", "urls": [PNT_CL_RSS_URL]},
            {"name": "La Hora", "factuality": "unknown", "urls": [LA_HORA_CL_RSS_URL]},
            {"name": "infogate.cl", "factuality": "unknown", "urls": [INFOGATE_CL_RSS_URL]},
            {"name": "redgol.cl", "factuality": "unknown", "urls": [REDGOL_CL_RSS_URL]},
            {"name": "duplos.cl", "factuality": "unknown", "urls": [DUPLOS_CL_RSS_URL]},
            {"name": "FMDOS", "factuality": "unknown", "urls": [FMDOS_RSS_URL]},
            {"name": "Radio Imagina", "factuality": "unknown", "urls": [RADIO_IMAGINA_RSS_URL]},
            {"name": "diarioestrategia.cl", "factuality": "unknown", "urls": [DIARIOESTRATEGIA_CL_RSS_URL]},
            {"name": "infoLibre.es", "factuality": "unknown", "urls": [INFOLIBRE_ES_RSS_URL]},
            {"name": "Depor", "factuality": "unknown", "urls": [DEPOR_RSS_URL]},
            {"name": "Doble Amarilla", "factuality": "unknown", "urls": [DOBLE_AMARILLA_RSS_URL]},
            {"name": "sport.es", "factuality": "unknown", "urls": [SPORT_ES_RSS_URL]},
            {"name": "El Economista", "factuality": "unknown", "urls": [EL_ECONOMISTA_RSS_URL]},
            {"name": "eldiariodechihuahua.mx", "factuality": "unknown", "urls": [EL_DIARIO_DE_CHIHUAHUA_RSS_URL]},
            {"name": "nmas.com.mx", "factuality": "unknown", "urls": [NMAS_RSS_URL]},
            {"name": "TV Azteca", "factuality": "unknown", "urls": [TV_AZTECA_RSS_URL]},
            {"name": "Vanguardia", "factuality": "unknown", "urls": [VANGUARDIA_MX_RSS_URL]},
            {"name": "elnorte.com", "factuality": "unknown", "urls": [EL_NORTE_RSS_URL]},
            {"name": "ADN 40", "factuality": "unknown", "urls": [ADN40_RSS_URL]},
            {"name": "aztecapuebla.com", "factuality": "unknown", "urls": [AZTECA_PUEBLA_RSS_URL]},
            {"name": "Independent Español", "factuality": "unknown", "urls": [INDEPENDIENTE_ESPANOL_RSS_URL]},
            {"name": "Proceso Digital", "factuality": "unknown", "urls": [PROCESO_DIGITAL_RSS_URL]},
        ]

        if factuality == "very_high":
            return very_high_profiles
        if factuality == "high":
            return high_profiles
        if factuality == "mixed":
            return mixed_profiles
        if factuality == "unknown":
            return unknown_profiles
        if factuality in {"low", "very_low"}:
            return []
        return very_high_profiles + high_profiles

    if source_language == "french":
        very_high_profiles = [
            {"name": "Le Parisien", "factuality": "very_high", "urls": [LE_PARISIEN_RSS_URL]},
            {"name": "Le Monde", "factuality": "very_high", "urls": [LE_MONDE_RSS_URL]},
            {"name": "Liberation", "factuality": "very_high", "urls": [LIBERATION_RSS_URL]},
            {"name": "France24 (FR)", "factuality": "very_high", "urls": [FRANCE24_FR_RSS_URL, FRANCE24_FR_RSS_FALLBACK_URL]},
        ]
        high_profiles = [
            {"name": "Le Figaro", "factuality": "high", "urls": [LE_FIGARO_RSS_URL]},
            {"name": "franceinfo.fr", "factuality": "high", "urls": [FRANCEINFO_RSS_URL]},
            {"name": "La Libre", "factuality": "high", "urls": [LA_LIBRE_RSS_URL]},
            {"name": "Radio-Canada (FR)", "factuality": "high", "urls": [RADIO_CANADA_FR_RSS_URL]},
        ]
        unknown_profiles = [
            {"name": "L'Equipe", "factuality": "unknown", "urls": [L_EQUIPE_RSS_FALLBACK_URL, L_EQUIPE_RSS_URL]},
            {"name": "Generation-NT", "factuality": "unknown", "urls": [GENERATION_NT_RSS_URL]},
        ]

        if factuality == "very_high":
            return very_high_profiles
        if factuality == "high":
            return high_profiles
        if factuality == "unknown":
            return unknown_profiles
        if factuality == "mixed":
            return []
        if factuality in {"low", "very_low"}:
            return []
        return very_high_profiles + high_profiles

    if source_language == "german":
        if factuality == "very_high":
            return [
                {"name": "ZEIT Online", "factuality": "very_high", "urls": [ZEIT_ONLINE_RSS_URL]},
                {"name": "Sueddeutsche Zeitung", "factuality": "very_high", "urls": [SUEDDEUTSCHE_RSS_URL]},
                {"name": "Spiegel", "factuality": "very_high", "urls": [SPIEGEL_RSS_URL]},
                {"name": "Welt", "factuality": "very_high", "urls": [WELT_RSS_URL]},
                {"name": "tz.de", "factuality": "very_high", "urls": [TZ_DE_RSS_URL]},
                {"name": "n-tv.de", "factuality": "very_high", "urls": [NTV_RSS_URL]},
            ]
        if factuality == "high":
            return [
                {"name": "Tagesschau", "factuality": "high", "urls": [TAGESSCHAU_RSS_URL]},
                {"name": "Handelsblatt", "factuality": "high", "urls": [HANDELSBLATT_RSS_URL]},
                {"name": "Focus.de", "factuality": "high", "urls": [FOCUS_RSS_URL]},
                {"name": "www.t-online.de", "factuality": "high", "urls": [T_ONLINE_RSS_URL]},
                {"name": "Deutschlandfunk", "factuality": "high", "urls": [DEUTSCHLANDFUNK_RSS_URL]},
                {"name": "wz.de", "factuality": "high", "urls": [WZ_DE_RSS_URL]},
            ]
        if factuality == "low":
            return []
        if factuality == "very_low":
            return [
                {"name": "COMPACT", "factuality": "very_low", "urls": [COMPACT_RSS_URL]},
            ]
        if factuality == "mixed":
            return [
                {"name": "Bild", "factuality": "mixed", "urls": [BILD_RSS_URL]},
            ]
        if factuality == "unknown":
            return [
                {"name": "sport.de", "factuality": "unknown", "urls": [SPORT_DE_RSS_URL]},
                {"name": "aachener-zeitung.de", "factuality": "unknown", "urls": [AACHENER_ZEITUNG_RSS_URL]},
                {"name": "Fussballdaten", "factuality": "unknown", "urls": [FUSSBALLDATEN_RSS_URL]},
                {"name": "onetz.de", "factuality": "unknown", "urls": [ONETZ_RSS_URL]},
                {"name": "sportschau.de", "factuality": "unknown", "urls": [SPORTSCHAU_DE_RSS_URL]},
                {"name": "LVZ - Leipziger Volkszeitung", "factuality": "unknown", "urls": [LVZ_RSS_URL]},
                {"name": "rnd.de", "factuality": "unknown", "urls": [RND_RSS_URL]},
                {"name": "Badische Neueste Nachrichten", "factuality": "unknown", "urls": [BADISCHE_NEUESTE_NACHRICHTEN_RSS_URL]},
                {"name": "mainwelle.de", "factuality": "unknown", "urls": [MAINWELLE_RSS_URL]},
                {"name": "nordbayern.de", "factuality": "unknown", "urls": [NORDBAYERN_RSS_URL]},
            ]

        return [
            {"name": "ZEIT Online", "factuality": "very_high", "urls": [ZEIT_ONLINE_RSS_URL]},
            {"name": "Sueddeutsche Zeitung", "factuality": "very_high", "urls": [SUEDDEUTSCHE_RSS_URL]},
            {"name": "Spiegel", "factuality": "very_high", "urls": [SPIEGEL_RSS_URL]},
            {"name": "Welt", "factuality": "very_high", "urls": [WELT_RSS_URL]},
            {"name": "tz.de", "factuality": "very_high", "urls": [TZ_DE_RSS_URL]},
            {"name": "n-tv.de", "factuality": "very_high", "urls": [NTV_RSS_URL]},
            {"name": "Tagesschau", "factuality": "high", "urls": [TAGESSCHAU_RSS_URL]},
            {"name": "Handelsblatt", "factuality": "high", "urls": [HANDELSBLATT_RSS_URL]},
            {"name": "Focus.de", "factuality": "high", "urls": [FOCUS_RSS_URL]},
            {"name": "www.t-online.de", "factuality": "high", "urls": [T_ONLINE_RSS_URL]},
            {"name": "Deutschlandfunk", "factuality": "high", "urls": [DEUTSCHLANDFUNK_RSS_URL]},
            {"name": "wz.de", "factuality": "high", "urls": [WZ_DE_RSS_URL]},
        ]

    if source_language == "dutch":
        if factuality == "very_high":
            return []
        if factuality == "high":
            return [
                {"name": "NOS", "factuality": "high", "urls": [NOS_RSS_URL]},
                {"name": "NRC Handelsblad", "factuality": "high", "urls": [NRC_RSS_URL]},
                {
                    "name": "De Telegraaf",
                    "factuality": "high",
                    "urls": [TELEGRAAF_RSS_URL, TELEGRAAF_RSS_FALLBACK_URL],
                },
            ]
        if factuality == "unknown":
            return [
                {"name": "rd.nl", "factuality": "unknown", "urls": [RDNL_RSS_URL]},
            ]
        if factuality == "mixed":
            return []
        if factuality in {"low", "very_low"}:
            return []

        return [
            {"name": "NOS", "factuality": "high", "urls": [NOS_RSS_URL]},
            {"name": "NRC Handelsblad", "factuality": "high", "urls": [NRC_RSS_URL]},
            {
                "name": "De Telegraaf",
                "factuality": "high",
                "urls": [TELEGRAAF_RSS_URL, TELEGRAAF_RSS_FALLBACK_URL],
            },
        ]

    return []


def _build_no_source_message(source_language, factuality):
    if source_language == "english":
        return (
            "No English source is configured for the selected factuality filter. "
            "Supported tiers are: default (high + very high), very high, high, mixed, unknown, low, very low."
        )
    if source_language == "german" and factuality == "low":
        return (
            "No German source is configured under 'low' factuality yet. "
            "Please choose 'very low', 'very high', 'high', 'mixed', 'unknown', or the default option."
        )
    if source_language == "german" and factuality == "very_low":
        return (
            "No German articles were retrieved from the configured 'very low' source at this time. "
            "Please try a broader query or a different factuality option."
        )
    if source_language == "spanish" and factuality == "unknown":
        return (
            "No Spanish articles were retrieved from the configured 'unknown' sources at this time. "
            "Please try a broader query or another factuality option."
        )
    if source_language == "spanish" and factuality in {"low", "very_low"}:
        return (
            "No Spanish source is configured under this factuality tier yet. "
            "Please choose 'very high', 'high', 'mixed', or the default option."
        )
    if source_language == "french" and factuality == "mixed":
        return (
            "No French source is configured under 'mixed' factuality yet. "
            "Please choose 'very high', 'high', 'unknown', or the default option."
        )
    if source_language == "french" and factuality in {"low", "very_low"}:
        return (
            "No French source is configured under this factuality tier yet. "
            "Please choose 'very high', 'high', 'unknown', or the default option."
        )
    if source_language == "dutch" and factuality == "mixed":
        return (
            "No Dutch source is configured under 'mixed' factuality yet. "
            "Please choose 'high', 'unknown', or the default option."
        )
    if source_language == "dutch" and factuality == "very_high":
        return (
            "No Dutch source is configured under 'very high' factuality yet. "
            "Please choose 'high', 'unknown', or the default option."
        )
    if source_language == "dutch" and factuality in {"low", "very_low"}:
        return (
            "No Dutch source is configured under this factuality tier yet. "
            "Please choose 'high', 'unknown', or the default option."
        )
    if source_language == "portuguese" and factuality not in {"high", "unknown"}:
        return (
            "No Portuguese source is configured under this factuality tier yet. "
            "Please choose 'high', 'unknown', or the default option."
        )
    if source_language == "ukrainian" and factuality not in {"high", "mixed", "unknown"}:
        return (
            "No Ukrainian source is configured under this factuality tier yet. "
            "Please choose 'high', 'mixed', 'unknown', or the default option."
        )
    if source_language == "russian" and factuality not in {"high", "unknown"}:
        return (
            "No Russian source is configured under this factuality tier yet. "
            "Please choose 'high', 'unknown', or the default option."
        )
    if source_language == "romanian" and factuality == "very_high":
        return (
            "No Romanian source is configured under 'very high' factuality yet. "
            "Please choose 'high', 'mixed', 'unknown', or the default option."
        )
    if source_language == "romanian" and factuality in {"low", "very_low"}:
        return (
            "No Romanian source is configured under this factuality tier yet. "
            "Please choose 'high', 'mixed', 'unknown', or the default option."
        )
    if source_language == "italian" and factuality != "unknown":
        return (
            "No Italian source is configured under this factuality tier yet. "
            "Please choose 'unknown'."
        )
    if source_language == "turkish" and factuality != "mixed":
        return (
            "No Turkish source is configured under this factuality tier yet. "
            "Please choose 'mixed'."
        )
    if source_language == "chinese" and factuality not in {"high", "mixed", "unknown"}:
        return (
            "No Chinese source is configured under this factuality tier yet. "
            "Please choose 'high', 'mixed', 'unknown', or the default option."
        )
    if source_language == "korean" and factuality not in {"high", "mixed", "unknown"}:
        return (
            "No Korean source is configured under this factuality tier yet. "
            "Please choose 'high', 'mixed', 'unknown', or the default option."
        )
    if source_language == "hindi" and factuality != "unknown":
        return (
            "No Hindi source is configured under this factuality tier yet. "
            "Please choose 'unknown'."
        )

    return "No sources are configured for the selected language and factuality filter."


def _add_recency_to_google_site_feeds(source_profiles, recency_days_max):
    """
    Curated sources defined as Google News `site:` searches return the oldest
    matches first unless the query carries a `when:Nd` term (e.g. site:cgtn.com
    alone returned items 100-3000 days old). Append the recency window to those
    feed URLs so the newest items are what we fetch.
    """
    days = max(1, _normalize_recency_days(recency_days_max))
    rewritten = []
    for profile in source_profiles or []:
        profile = dict(profile or {})
        new_urls = []
        for url in profile.get("urls") or []:
            url = str(url or "")
            parsed = urlparse(url)
            if parsed.netloc == "news.google.com" and parsed.path.startswith("/rss/search"):
                params = parse_qs(parsed.query, keep_blank_values=True)
                q = (params.get("q") or [""])[0]
                if re.search(r"\bsite:", q, flags=re.IGNORECASE) and not re.search(r"\bwhen:\d+[dhm]\b", q, flags=re.IGNORECASE):
                    params["q"] = [f"{q} when:{days}d"]
                    url = urlunparse(parsed._replace(query=urlencode({k: v[0] for k, v in params.items()}, safe=":")))
            new_urls.append(url)
        profile["urls"] = new_urls
        rewritten.append(profile)
    return rewritten


def get_source_profiles_for_filtering(
    source_language="english",
    factuality=FACTUALITY_DEFAULT,
    readership_min_daily=0,
    readership_max_daily=20000000,
):
    normalized_source = _normalize_source_language(source_language)
    normalized_factuality = _normalize_factuality(factuality)
    source_profiles = _dedupe_source_profiles(
        _select_source_profiles(normalized_source, normalized_factuality)
    )
    return _apply_readership_threshold_to_source_profiles(
        source_profiles,
        readership_min_daily=readership_min_daily,
        readership_max_daily=readership_max_daily,
    )


def collect_google_news_articles(
    query_list,
    article_counter=30,
    source_language="english",
    recency_days=DEFAULT_QUERY_RECENCY_DAYS,
    recency_days_min=None,
    recency_days_max=None,
    include_diagnostics=False,
):
    """
    Collect Google News articles using only query + recency window.
    This path intentionally does not apply factuality, readership, or curated-domain filtering.
    """
    normalized_source = _normalize_source_language(source_language)
    normalized_recency_min_days, normalized_recency_max_days = _normalize_recency_window(
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max if recency_days_max is not None else recency_days,
    )
    source_language_code = SOURCE_TO_LANGUAGE_CODE.get(normalized_source, "en")

    raw_queries, translated_queries, query_terms = _prepare_queries_for_source_language(
        query_list, source_language_code
    )
    queries = translated_queries or raw_queries or [str(query or "").strip() for query in (query_list or [])]
    queries = [query for query in queries if query]

    if not queries:
        diagnostics = {
            "source_language": normalized_source,
            "source_language_code": source_language_code,
            "recency_days": normalized_recency_max_days,
            "recency_days_min": normalized_recency_min_days,
            "recency_days_max": normalized_recency_max_days,
            "query_count": 0,
            "google_candidates_raw": 0,
            "google_final_count": 0,
        }
        return ([], diagnostics) if include_diagnostics else []

    google_items = _collect_query_language_fallback_items(
        queries=queries,
        source_language=source_language_code,
        source_factuality="unknown",
        recency_days=normalized_recency_max_days,
    )
    google_articles, _google_gate_stats = _convert_query_fallback_items_to_articles(
        google_items,
        source_language_code,
        article_counter=article_counter,
        query_terms=query_terms,
        recency_days_min=normalized_recency_min_days,
        recency_days_max=normalized_recency_max_days,
    )
    google_articles = _dedupe_articles(google_articles or [])
    google_articles, recency_stats = _filter_articles_by_recency_window(
        google_articles,
        recency_days_min=normalized_recency_min_days,
        recency_days_max=normalized_recency_max_days,
    )
    ranked_articles = _score_and_rank_articles(google_articles, query_terms)
    final_articles = ranked_articles[: max(1, int(article_counter or 30))]

    for article in final_articles:
        article["url"] = _canonicalize_google_news_url(article.get("url", ""))

    # Trust badges for supplemental items too (now that they carry real publisher names).
    if final_articles:
        try:
            from groundnews_loader import annotate_article
            for art in final_articles:
                annotate_article(art, source_name_attr="source")
        except Exception as e:
            logging.debug(f"[user_search_apis] groundnews annotate skipped: {e}")

    diagnostics = {
        "source_language": normalized_source,
        "source_language_code": source_language_code,
        "recency_days": normalized_recency_max_days,
        "recency_days_min": normalized_recency_min_days,
        "recency_days_max": normalized_recency_max_days,
        "query_count": len(queries),
        "google_candidates_raw": len(google_items or []),
        "google_final_count": len(final_articles),
        "pretranslation_gate": _google_gate_stats or {},
        "recency_window_filter": recency_stats,
    }
    if include_diagnostics:
        return final_articles, diagnostics
    return final_articles


def _add_free_source_articles(articles, query_list, collector_stats, recency_days):
    """Merge keyless sources (Bing News, Hacker News, GDELT, topic feeds) into the collected articles."""
    try:
        import free_news_sources
        _, translated_queries, _ = _prepare_queries_for_source_language(query_list, "en")
        queries = translated_queries or [str(q or "").strip() for q in (query_list or [])]
        items, free_stats = free_news_sources.collect_free_items(queries, _extract_rss_items, recency_days=recency_days)
    except Exception as exc:
        logging.warning("[free_sources] skipped: %s", exc)
        return articles
    if isinstance(collector_stats, dict):
        collector_stats["free_sources"] = free_stats
    extra = []
    for item in items:
        title = str(item.get("title_original") or "").strip()
        url = str(item.get("url") or "").strip()
        if not title or not url:
            continue
        thumb = str(item.get("thumbnail_url") or item.get("image_url") or "").strip()
        extra.append({
            "title": title, "title_original": title,
            "description": str(item.get("description_original") or "").strip(),
            "description_original": str(item.get("description_original") or "").strip(),
            "url": url, "publishedAt": item.get("publishedAt", ""),
            "source": item.get("source", "Free news source"), "source_language": "en",
            "source_factuality": item.get("source_factuality", "unknown"),
            "thumbnail_url": thumb, "image_url": thumb, "resolved_thumbnail_url": thumb,
            "resolved_source_url": str(item.get("resolved_source_url") or url).strip(),
            "free_source": True,
        })
    return list(articles) + extra


def collect_articles(
    query_list,
    article_counter=30,
    source_language="english",
    factuality=FACTUALITY_DEFAULT,
    recency_days=DEFAULT_QUERY_RECENCY_DAYS,
    recency_days_min=None,
    recency_days_max=None,
    readership_min_daily=0,
    readership_max_daily=20000000,
    include_diagnostics=False,
):
    """
    Fetch and aggregate articles based on source language and factuality.

    Spanish sources:
    - very_high: El Pais + El Mundo + La Vanguardia + 20minutos + Infobae + La Nacion
    - high: ABC + Clarin + eldiario.es + Reforma + La Tercera + BioBioChile + Diario.mx + El Financiero + SDPNoticias
    - mixed: Libertad Digital
    - unknown: La Nacion (CL) + El Espanol + El Universal + El Periodico + OKDIARIO + CNN Chile + expanded LATAM set
    - default (high_or_very_high): very_high + high Spanish outlets

    French sources:
    - very_high: Le Parisien + Le Monde + Liberation + France24 (FR)
    - high: Le Figaro + franceinfo.fr + La Libre + Radio-Canada (FR)
    - unknown: L'Equipe
    - default (high_or_very_high): very_high + high French outlets
    - mixed: currently unsupported

    German sources:
    - very_high: ZEIT Online + Sueddeutsche Zeitung + Spiegel + Welt + tz.de + n-tv.de
    - high: Tagesschau + Handelsblatt + Focus.de + www.t-online.de + Deutschlandfunk + wz.de
    - mixed: Bild
    - unknown: sport.de + aachener-zeitung.de + Fussballdaten + onetz.de + sportschau.de + LVZ + rnd.de + others
    - default (high_or_very_high): very_high + high

    Dutch sources:
    - high: NOS + NRC Handelsblad + De Telegraaf
    - unknown: rd.nl
    - default (high_or_very_high): high
    - mixed / very_high: currently unsupported

    Portuguese sources:
    - high: Globo
    - unknown: CNN Brasil + Jovem Pan News + Folha de S.Paulo
    - default (high_or_very_high): high Portuguese outlets
    - other tiers: currently unsupported

    Ukrainian sources:
    - high: censor.net
    - mixed: Kyiv Post
    - unknown: babel.ua + liga.net + rbc.ua + TSN.ua + ZN.UA + Korrespondent.net + unn.ua + espreso.tv + glavcom.ua
    - default (high_or_very_high): high Ukrainian outlets
    - other tiers: currently unsupported

    Russian sources:
    - high: Meduza + Mediazona + charter97.org
    - unknown: currenttime.tv + RTVI + istories.media
    - default (high_or_very_high): high Russian outlets
    - other tiers: currently unsupported

    Romanian sources:
    - high: Digi 24 + Hot News + News.ro
    - mixed: REALITATEA.NET + romaniatv.net
    - unknown: Adevarul + antena3.ro + Stirile Antena 1 Observator + Stirile Pro TV + Mediafax
    - default (high_or_very_high): high Romanian outlets

    Italian sources:
    - unknown: Internazionale
    - other tiers: currently unsupported

    Turkish sources:
    - mixed: Anadolu Ajansi
    - other tiers: currently unsupported

    English sources:
    - very_high: ABC News + Associated Press + Reuters + NPR + PBS NewsHour + ProPublica + expanded set
    - high: Washington Post + Hamilton Spectator + The Independent + WBAL-TV + Straits Times + expanded set
    - mixed: The Star (MY) + Daily Express (UK) + Daily Mirror (UK) + India Today + Times of India
    - unknown: Sportsnet + KULR-TV + Economic Times + Brisbane Times + eNCA (+ expanded set)
    - low: Zero Hedge
    - very_low: InfoWars
    - default (high_or_very_high): very_high + high
    """
    normalized_source = _normalize_source_language(source_language)
    normalized_factuality = _normalize_factuality(factuality)
    normalized_recency_min_days, normalized_recency_max_days = _normalize_recency_window(
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max if recency_days_max is not None else recency_days,
    )

    normalized_readership_min_daily = _normalize_readership_min_daily(readership_min_daily, default_value=0)
    normalized_readership_max_daily = _normalize_readership_max_daily(readership_max_daily, default_value=20000000)
    if normalized_readership_max_daily < normalized_readership_min_daily:
        normalized_readership_max_daily = normalized_readership_min_daily
    source_profiles = get_source_profiles_for_filtering(
        source_language=normalized_source,
        factuality=normalized_factuality,
        readership_min_daily=normalized_readership_min_daily,
        readership_max_daily=normalized_readership_max_daily,
    )
    if not source_profiles:
        raise NoSourceMatchError(_build_no_source_message(normalized_source, normalized_factuality))

    collector_map = {
        "spanish": _collect_spanish_articles,
        "french": _collect_french_articles,
        "german": _collect_german_articles,
        "dutch": _collect_dutch_articles,
        "portuguese": _collect_portuguese_articles,
        "ukrainian": _collect_ukrainian_articles,
        "russian": _collect_russian_articles,
        "romanian": _collect_romanian_articles,
        "italian": _collect_italian_articles,
        "turkish": _collect_turkish_articles,
        "chinese": _collect_chinese_articles,
        "korean": _collect_korean_articles,
        "hindi": _collect_hindi_articles,
        "english": _collect_english_hybrid_articles,
    }
    collector_fn = collector_map.get(normalized_source, _collect_english_articles)
    source_profiles = _add_recency_to_google_site_feeds(source_profiles, normalized_recency_max_days)

    if collector_fn is _collect_english_articles:
        collector_result = collector_fn(
            query_list,
            article_counter=article_counter,
            return_stats=True,
        )
    else:
        collector_result = collector_fn(
            query_list,
            source_profiles=source_profiles,
            article_counter=article_counter,
            return_stats=True,
            recency_days_min=normalized_recency_min_days,
            recency_days_max=normalized_recency_max_days,
        )

    if isinstance(collector_result, tuple) and len(collector_result) == 2:
        articles, collector_stats = collector_result
    else:
        articles = collector_result or []
        collector_stats = _build_collector_stats(articles, articles, articles)

    articles = list(articles or [])
    if normalized_source == "english":
        articles = _add_free_source_articles(articles, query_list, collector_stats, normalized_recency_max_days)

    allowed_domains = _extract_allowed_domains_from_source_profiles(source_profiles)
    merged_articles = _dedupe_articles(articles or [])
    merged_articles, merged_recency_stats = _filter_articles_by_recency_window(
        merged_articles,
        recency_days_min=normalized_recency_min_days,
        recency_days_max=normalized_recency_max_days,
    )
    collector_stats = dict(collector_stats or {})
    collector_stats["hybrid_union_candidates"] = len(merged_articles)
    collector_stats["recency_window_filter"] = merged_recency_stats

    recall_result = _ensure_query_recall_articles(
        merged_articles,
        query_list,
        normalized_source,
        normalized_factuality,
        article_counter,
        recency_days=normalized_recency_max_days,
        recency_days_min=normalized_recency_min_days,
        recency_days_max=normalized_recency_max_days,
        allowed_domains=allowed_domains,
        return_stats=True,
    )
    if isinstance(recall_result, tuple) and len(recall_result) == 2:
        final_articles, recall_stats = recall_result
    else:
        final_articles = recall_result or []
        recall_stats = {}

    diagnostics = {
        "source_language": normalized_source,
        "factuality": normalized_factuality,
        "recency_days": normalized_recency_max_days,
        "recency_days_min": normalized_recency_min_days,
        "recency_days_max": normalized_recency_max_days,
        "readership_min_daily": normalized_readership_min_daily,
        "readership_max_daily": normalized_readership_max_daily,
        "collector": collector_stats or {},
        "recall": recall_stats or {},
        "final_citations": len(final_articles or []),
    }

    pre_recall_ranked = _score_and_rank_articles(merged_articles or [], set((recall_stats or {}).get("query_terms") or []))
    pre_recall_top = pre_recall_ranked[: min(10, max(1, int(article_counter or 30)))]
    final_top = (final_articles or [])[: min(10, max(1, int(article_counter or 30)))]
    pre_keys = {
        (str(item.get("url") or "").strip().lower(), _normalize_text(item.get("title_original") or item.get("title") or ""))
        for item in pre_recall_top
    }
    final_keys = {
        (str(item.get("url") or "").strip().lower(), _normalize_text(item.get("title_original") or item.get("title") or ""))
        for item in final_top
    }
    dropped_pre_top = max(0, len(pre_keys - final_keys))

    _append_retrieval_log(
        {
            "event": "collect_articles",
            "source_language": normalized_source,
            "factuality": normalized_factuality,
            "recency_days": normalized_recency_max_days,
            "recency_days_min": normalized_recency_min_days,
            "recency_days_max": normalized_recency_max_days,
            "readership_min_daily": normalized_readership_min_daily,
            "readership_max_daily": normalized_readership_max_daily,
            "query_list": [str(query or "") for query in (query_list or [])][:10],
            "translated_queries": list((recall_stats or {}).get("translated_queries") or [])[:10],
            "collector_stats": collector_stats or {},
            "recall_stats": recall_stats or {},
            "source_profiles": [
                {
                    "name": str((profile or {}).get("name") or ""),
                    "factuality": str((profile or {}).get("factuality") or ""),
                    "daily_visits": (profile or {}).get("daily_visits", 0),
                }
                for profile in (source_profiles or [])
            ],
            "pre_recall_top": [_article_log_view(item) for item in pre_recall_top],
            "post_recall_top": [_article_log_view(item) for item in final_top],
            "pre_recall_candidate_count": len(merged_articles or []),
            "post_recall_candidate_count": len(final_articles or []),
            "pre_top_dropped_count": dropped_pre_top,
        }
    )

    if final_articles:
        try:
            from groundnews_loader import annotate_article
            for art in final_articles:
                annotate_article(art, source_name_attr="source")
        except Exception as e:
            logging.debug(f"[user_search_apis] groundnews annotate skipped: {e}")

    if include_diagnostics:
        return final_articles, diagnostics
    return final_articles

