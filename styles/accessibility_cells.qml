<?xml version='1.0' encoding='utf-8'?>
<qgis version="3.34.0" styleCategories="Symbology">
  <renderer-v2 type="categorizedSymbol" attr="time_band" symbollevels="0" enableorderby="0">
    <categories>
      <category value="00-15" label="0–15 min" symbol="0" render="true" type="string" />
      <category value="15-30" label="&gt;15–30 min" symbol="1" render="true" type="string" />
      <category value="30-45" label="&gt;30–45 min" symbol="2" render="true" type="string" />
      <category value="45-60" label="&gt;45–60 min" symbol="3" render="true" type="string" />
      <category value="&gt;60" label="Over 60 min" symbol="4" render="true" type="string" />
      <category value="unreached" label="Unreached within horizon" symbol="5" render="true" type="string" />
    </categories>
    <symbols>
      <symbol type="fill" name="0" alpha="1" clip_to_extent="1">
        <layer class="SimpleFill" enabled="1" locked="0" pass="0">
          <Option type="Map">
            <Option name="color" value="254,224,139,255" type="QString" />
            <Option name="style" value="solid" type="QString" />
            <Option name="outline_style" value="no" type="QString" />
          </Option>
        </layer>
      </symbol>
      <symbol type="fill" name="1" alpha="1" clip_to_extent="1">
        <layer class="SimpleFill" enabled="1" locked="0" pass="0">
          <Option type="Map">
            <Option name="color" value="94,201,159,255" type="QString" />
            <Option name="style" value="solid" type="QString" />
            <Option name="outline_style" value="no" type="QString" />
          </Option>
        </layer>
      </symbol>
      <symbol type="fill" name="2" alpha="1" clip_to_extent="1">
        <layer class="SimpleFill" enabled="1" locked="0" pass="0">
          <Option type="Map">
            <Option name="color" value="33,145,140,255" type="QString" />
            <Option name="style" value="solid" type="QString" />
            <Option name="outline_style" value="no" type="QString" />
          </Option>
        </layer>
      </symbol>
      <symbol type="fill" name="3" alpha="1" clip_to_extent="1">
        <layer class="SimpleFill" enabled="1" locked="0" pass="0">
          <Option type="Map">
            <Option name="color" value="49,75,129,255" type="QString" />
            <Option name="style" value="solid" type="QString" />
            <Option name="outline_style" value="no" type="QString" />
          </Option>
        </layer>
      </symbol>
      <symbol type="fill" name="4" alpha="1" clip_to_extent="1">
        <layer class="SimpleFill" enabled="1" locked="0" pass="0">
          <Option type="Map">
            <Option name="color" value="151,163,183,140" type="QString" />
            <Option name="style" value="solid" type="QString" />
            <Option name="outline_style" value="no" type="QString" />
          </Option>
        </layer>
      </symbol>
      <symbol type="fill" name="5" alpha="1" clip_to_extent="1">
        <layer class="SimpleFill" enabled="1" locked="0" pass="0">
          <Option type="Map">
            <Option name="color" value="180,180,180,50" type="QString" />
            <Option name="style" value="solid" type="QString" />
            <Option name="outline_style" value="no" type="QString" />
          </Option>
        </layer>
      </symbol>
    </symbols>
  </renderer-v2>
</qgis>