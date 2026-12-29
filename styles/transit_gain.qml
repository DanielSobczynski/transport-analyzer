<?xml version='1.0' encoding='utf-8'?>
<qgis version="3.34.0" styleCategories="Symbology">
  <renderer-v2 type="categorizedSymbol" attr="gain_band" symbollevels="0" enableorderby="0">
    <categories>
      <category value="walk_best" label="Walking fastest or tied" symbol="0" render="true" type="string" />
      <category value="up_to_10" label="Up to 10 min saved" symbol="1" render="true" type="string" />
      <category value="10_to_20" label="Over 10 to 20 min" symbol="2" render="true" type="string" />
      <category value="20_to_30" label="Over 20 to 30 min" symbol="3" render="true" type="string" />
      <category value="over_30" label="Over 30 min saved" symbol="4" render="true" type="string" />
      <category value="transit_only" label="Only transit within horizon" symbol="5" render="true" type="string" />
      <category value="unreached" label="Unreached within horizon" symbol="6" render="true" type="string" />
    </categories>
    <symbols>
      <symbol type="fill" name="0" alpha="1" clip_to_extent="1">
        <layer class="SimpleFill" enabled="1" locked="0" pass="0">
          <Option type="Map">
            <Option name="color" value="190,200,211,200" type="QString" />
            <Option name="style" value="solid" type="QString" />
            <Option name="outline_style" value="no" type="QString" />
          </Option>
        </layer>
      </symbol>
      <symbol type="fill" name="1" alpha="1" clip_to_extent="1">
        <layer class="SimpleFill" enabled="1" locked="0" pass="0">
          <Option type="Map">
            <Option name="color" value="194,234,216,255" type="QString" />
            <Option name="style" value="solid" type="QString" />
            <Option name="outline_style" value="no" type="QString" />
          </Option>
        </layer>
      </symbol>
      <symbol type="fill" name="2" alpha="1" clip_to_extent="1">
        <layer class="SimpleFill" enabled="1" locked="0" pass="0">
          <Option type="Map">
            <Option name="color" value="96,197,173,255" type="QString" />
            <Option name="style" value="solid" type="QString" />
            <Option name="outline_style" value="no" type="QString" />
          </Option>
        </layer>
      </symbol>
      <symbol type="fill" name="3" alpha="1" clip_to_extent="1">
        <layer class="SimpleFill" enabled="1" locked="0" pass="0">
          <Option type="Map">
            <Option name="color" value="18,144,148,255" type="QString" />
            <Option name="style" value="solid" type="QString" />
            <Option name="outline_style" value="no" type="QString" />
          </Option>
        </layer>
      </symbol>
      <symbol type="fill" name="4" alpha="1" clip_to_extent="1">
        <layer class="SimpleFill" enabled="1" locked="0" pass="0">
          <Option type="Map">
            <Option name="color" value="23,69,106,255" type="QString" />
            <Option name="style" value="solid" type="QString" />
            <Option name="outline_style" value="no" type="QString" />
          </Option>
        </layer>
      </symbol>
      <symbol type="fill" name="5" alpha="1" clip_to_extent="1">
        <layer class="SimpleFill" enabled="1" locked="0" pass="0">
          <Option type="Map">
            <Option name="color" value="218,101,39,255" type="QString" />
            <Option name="style" value="solid" type="QString" />
            <Option name="outline_style" value="no" type="QString" />
          </Option>
        </layer>
      </symbol>
      <symbol type="fill" name="6" alpha="1" clip_to_extent="1">
        <layer class="SimpleFill" enabled="1" locked="0" pass="0">
          <Option type="Map">
            <Option name="color" value="160,165,180,40" type="QString" />
            <Option name="style" value="solid" type="QString" />
            <Option name="outline_style" value="no" type="QString" />
          </Option>
        </layer>
      </symbol>
    </symbols>
  </renderer-v2>
</qgis>