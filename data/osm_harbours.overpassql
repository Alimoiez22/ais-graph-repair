[out:json][timeout:60];
(
  nwr["harbour"="yes"](54.4,7.8,58.0,15.5);
  nwr["landuse"="harbour"](54.4,7.8,58.0,15.5);
  nwr["landuse"="port"](54.4,7.8,58.0,15.5);
  nwr["industrial"="port"](54.4,7.8,58.0,15.5);
  nwr["leisure"="marina"](54.4,7.8,58.0,15.5);
);
out geom;
